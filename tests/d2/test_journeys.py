"""Offline CLI, authored dev reference diagnostics and provider seam checks."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from reqsim.agents import create_reference
from reqsim.agents.oracle import OracleReference
from reqsim.controller.episode import compose_public_episode
from reqsim.runner.grid import CELLS
from reqsim.runner.replay import verify_snapshot
from reqsim.world.db import runtime_path

ROOT = Path(__file__).resolve().parents[2]
CORE = {"schema_version", "initial_register", "register", "revisions", "state_hash", "events", "terminal"}


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "reqsim.cli", *map(str, args)],
                          cwd=cwd, capture_output=True, text=True)


def test_cli_demo_replay_export_negative_controls(tmp_path):
    source, exported = tmp_path / "demo.json", tmp_path / "export.json"
    result = cli("demo", "--offline", "--out", source, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("SAMPLE / SIMULATED, not measured research")
    snapshot = json.loads(source.read_text())
    assert snapshot["register"] == {"delivery": {"skip_days": 2}}
    assert snapshot["counters"]["calls"] == 4
    assert snapshot["counters"]["gate_lexicon_denials"] == 1
    assert snapshot["counters"]["unlocking_empty_asks"] == 1
    assert snapshot["status"] == "submitted" and snapshot["terminal"]
    assert cli("replay", source, cwd=tmp_path).returncode == 0
    assert cli("export-final", source, "--out", exported, cwd=tmp_path).returncode == 0
    assert exported.read_bytes() == source.read_bytes()
    before = exported.read_bytes()
    assert cli("export-final", source, "--out", exported).returncode == 2
    assert exported.read_bytes() == before
    snapshot["register"]["delivery"]["skip_days"] = 99
    corrupted = tmp_path / "corrupted.json"
    corrupted.write_text(json.dumps(snapshot))
    assert cli("replay", corrupted).returncode == 2


def sample_inputs(tmp_path, outputs=None):
    public = json.loads((ROOT / "data/public/projections/sample-01.json").read_text())
    data = {"scenarios": [{"scenario_id": public["scenario_id"], "cells": {cell: deepcopy(public) for cell in CELLS}}]}
    values = {"data": data, "provider": {"mode": "authored-replay", "model": "SAMPLE/replay",
                                             "outputs": outputs or ['{"tool":"submit","arguments":{}}']},
              "matcher": {"mode": "not-executed"}, "protocol": {"sample": True}, "schema": {"sample": True}}
    paths = {}
    for name, value in values.items():
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_text(json.dumps(value), encoding="utf-8")
    paths["prompt"] = tmp_path / "prompt.txt"
    paths["prompt"].write_text("Original public SAMPLE prompt", encoding="utf-8")
    pins = {name + "_hash": sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    pin_path = tmp_path / "pins.json"
    pin_path.write_text(json.dumps(pins))
    args = ["run", "--sample-public-only", "--seed", "22", "--pins", str(pin_path)]
    for name, path in paths.items():
        args += ["--" + name, str(path)]
    return args, paths, pin_path


def test_four_cell_cli_reference_and_replay_journey(tmp_path):
    args, _, _ = sample_inputs(tmp_path)
    out = runtime_path("d2-cli", uuid.uuid4().hex).with_suffix("")
    for agent in ("literal", "ask_all_public", "random_edit", "replay"):
        args += ["--agent", agent]
    result = cli(*args, "--out", out, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["sample"] and not document["inference_allowed"]
    episodes = document["rows"]
    assert len(episodes) == 16
    assert {row["status"] for row in episodes} == {"completed"}
    for row in episodes:
        snapshot = row.get("result", row)
        assert snapshot["status"] == "submitted"
        verify_snapshot({key: snapshot[key] for key in CORE})


@pytest.mark.parametrize("defect", ["pins", "provider", "projection", "output"])
def test_cli_refuses_resources_before_campaign_effects(tmp_path, defect):
    args, paths, pin_path = sample_inputs(tmp_path)
    if defect == "pins":
        paths["prompt"].write_text("modified")
    elif defect == "provider":
        paths["provider"].write_text(json.dumps({"mode": "live", "model": "x", "outputs": []}))
    elif defect == "projection":
        data = json.loads(paths["data"].read_text())
        data["scenarios"][0]["cells"]["ACCESS_FREE"]["gold"] = "PRIVATE"
        paths["data"].write_text(json.dumps(data))
    if defect in {"provider", "projection"}:
        pin_path.write_text(json.dumps({name + "_hash": sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}))
    out = tmp_path / "outside" if defect == "output" else runtime_path("d2-cli", uuid.uuid4().hex).with_suffix("")
    result = cli(*args, "--agent", "replay", "--out", out)
    assert result.returncode == 2, result.stdout + result.stderr
    assert not out.exists()


@pytest.mark.parametrize("scenario", sorted((ROOT / "data/dev/scenarios").glob("*.json")), ids=lambda path: path.stem)
def test_dev_oracle_and_literal_diagnostics(scenario):
    from reqsim_eval.spec import ScenarioSpec
    from reqsim_eval.spec.models import public_projection
    from reqsim_eval.reqgrade.grader import grade
    spec = ScenarioSpec.model_validate_json(scenario.read_text())
    public = public_projection(spec).model_dump(mode="json")
    reference_edits = [{"requirement_id": req, "clause": clause, "new_value": value}
                       for req, clauses in spec.reference_final.items() for clause, value in clauses.items()
                       if spec.register_before[req][clause] != value or type(spec.register_before[req][clause]) is not type(value)]
    # Authored dev has three binding constraints per scenario; literal's frozen
    # exact structured parser does not infer edits from these prose tickets.
    assert len([item for item in spec.constraints if item.binding]) == 3
    for cell in CELLS:
        oracle = compose_public_episode(public, cell=cell, runner=OracleReference(reference_edits), public_spec={})
        score = grade(spec.register_before, oracle["register"], spec)
        assert oracle["status"] == "submitted" and score["misses"] == 0
        assert score["wrong_change_count"] == 0 and score["goal_achieved"]
        literal = compose_public_episode(public, cell=cell, runner=create_reference("literal"), public_spec={})
        score = grade(spec.register_before, literal["register"], spec)
        assert literal["status"] == "submitted" and literal["register"] == spec.register_before
        assert score["misses"] == 3 and score["wrong_change_count"] == 0


def test_public_references_no_private_factory_and_deterministic_reset():
    public = json.loads((ROOT / "data/public/projections/sample-01.json").read_text())
    with pytest.raises(ValueError):
        create_reference("oracle")
    runner = create_reference("random_edit", seed=7)
    first = compose_public_episode(public, cell="ACCESS_FREE", runner=runner, public_spec={"seed": 7})
    second = compose_public_episode(public, cell="ACCESS_FREE", runner=runner, public_spec={"seed": 7})
    assert first == second and first["counters"]["proposed_edits"] == 8
    assert public["register_before"] != first["register"]


def test_real_mock_model_invalid_output_accounting_and_startup(tmp_path):
    from reqsim.cli import _validated_action
    from reqsim.providers.mock import MockReplayProvider
    from reqsim.runner.ledger import RecordOnlyLedger
    from reqsim.runner.model import ModelRunner
    from reqsim.runner.port import ModelRunnerAdapter, project_model_observation
    public = json.loads((ROOT / "data/public/projections/sample-01.json").read_text())
    outputs = ['{"tool":"ask","arguments":{}}', '{"tool":"edit","arguments":{}}']
    ledger = RecordOnlyLedger(tmp_path / "attempts.jsonl")
    model = ModelRunner(provider=MockReplayProvider(outputs), ledger=ledger, prompt="PUBLIC",
                        project_observation=project_model_observation, validate_action=_validated_action)
    result = compose_public_episode(public, cell="ACCESS_FREE", runner=ModelRunnerAdapter(model, model="SAMPLE/replay"),
                                    public_spec={"trial_id": "opaque", "seed": 0, "prompt_hash": sha256(b"PUBLIC").hexdigest(), "schema_hash": "s"})
    assert result["status"] == "invalid_actions"
    assert result["counters"]["calls"] == 2 and result["counters"]["asks"] == 1
    assert result["counters"]["proposed_edits"] == 1
    assert result["runner_receipt"]["steps"] == 2
    assert not result["runner_receipt"]["ambiguous_attempts"]
    assert len(ledger.path.read_text().splitlines()) == 4


@pytest.mark.parametrize("sample", ["sample-01", "sample-02", "sample-03"])
@pytest.mark.parametrize("cell", CELLS)
def test_ask_all_public_sample_prose_is_completed_but_not_goal_success(sample, cell):
    """INT smoke: campaign exit0 must not hide this reference's parser limit.

    Reproduce the real trusted SAMPLE broker/FULL-ticket composition, then
    grade the actual final state separately from terminal/controller status.
    No report-producer success or inference flag is used as a scoring oracle.
    """
    from reqsim.stakeholders.engine import StakeholderBroker
    from reqsim_eval.spec import ScenarioSpec
    from reqsim_eval.spec.models import public_projection, build_full_ticket
    from reqsim_eval.reqgrade.grader import grade

    spec = ScenarioSpec.model_validate_json((ROOT / f"data/public/samples/{sample}.json").read_text())
    public = public_projection(spec).model_dump(mode="json")
    if cell == "FULL":
        public["ticket"] = build_full_ticket(spec)
    broker = StakeholderBroker.from_evaluator_facts(
        [fact.model_dump(mode="json") for fact in spec.facts], spec.public.model_dump(mode="json"))
    result = compose_public_episode(public, cell=cell, runner=create_reference("ask_all_public"),
                                    public_spec={"trial_id": "opaque-sample-diagnostic"},
                                    broker=broker.for_episode("opaque-sample-diagnostic"))
    score = grade(spec.register_before, result["register"], spec)
    assert result["status"] == "submitted" and result["terminal"]
    assert result["counters"]["calls"] == 4 and result["counters"]["asks"] == 3
    assert result["counters"]["proposed_edits"] == 0
    assert result["register"] == spec.register_before
    assert not score["goal_achieved"] and not score["state_satisfied"]
    assert score["misses"] == 3 and score["wrong_change_count"] == 0
    verify_snapshot({key: result[key] for key in CORE})
