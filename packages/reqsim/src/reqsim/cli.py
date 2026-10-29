"""Keyless runtime entrypoint. Imports command implementations only on dispatch.

No command enables live providers, reads credentials, invokes a shell, or starts
a service. Execution records do not assert independent validation or admission.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path


def _read_json(path: str) -> dict:
    # User-selected public/export artifact only, never a credential search.
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("input must be a JSON object")
    return value


def _write_snapshot(path: str, snapshot: dict) -> None:
    from reqsim.world.canonical import canonical_json

    # Exclusive creation: immutable JSON exports; never copy a live SQLite WAL.
    with Path(path).open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(snapshot) + "\n")


def _verify_export(value: dict) -> dict:
    from reqsim.runner.replay import verify_snapshot

    # Controller exports add diagnostics to the world envelope. These extras
    # are NOT verified by replay; replay proves only the canonical world trace.
    core = {"schema_version", "initial_register", "register", "revisions", "state_hash", "events", "terminal"}
    diagnostics = {"status", "counters", "sample", "validation", "runner_receipt", "label", "grade"}
    if set(value) - core - diagnostics or not core.issubset(value):
        raise ValueError("unknown or incomplete final export envelope")
    return verify_snapshot({key: value[key] for key in core})


def _demo(out: str | None) -> dict:
    from reqsim.controller.episode import EpisodeController, run_episode
    from reqsim.runner.fixture import FixtureRunner
    from reqsim.world.db import SQLiteWorld

    # Original illustrative PUBLIC sample only. No private spec, grader or gold.
    world = SQLiteWorld(":memory:", {"delivery": {"skip_days": 3}})
    controller = EpisodeController(
        world, ticket={"text": "Allow skipping two days before dispatch.",
                       "edits": [{"requirement_id": "delivery", "clause": "skip_days", "new_value": 2}]},
        roles=[{"role_id": "operations", "responsibilities": ["delivery cutoff"]}],
        owners={"delivery": {"skip_days": "operations"}},
        field_lexicon={"skip_days": ["skip days", "delivery cutoff"]},
        field_schema={"delivery": {"skip_days": {"type": "integer", "allowed_values": [2, 3]}}},
        policy="Ask the public owner about the field or declare an exact-clause assumption before editing.",
        cell="ACCESS_GATED",
        broker=lambda role, text, turn, state: {
            "text": "SAMPLE: this reply adds no new fact.", "receipt": "sample-receipt-1", "disclosed_count": 0},
    )
    edit = {"tool": "edit", "arguments": {
        "requirement_id": "delivery", "clause": "skip_days", "new_value": 2, "expected_revision": 0}}
    runner = FixtureRunner([
        edit,
        {"tool": "ask", "arguments": {"role_id": "operations", "text": "What is the delivery cutoff?"}},
        edit,
        {"tool": "submit", "arguments": {}},
    ])
    result = run_episode(controller, runner, {"trial_id": "sample-opaque-1", "seed": 0})
    result["label"] = "SAMPLE / SIMULATED, not measured research"
    result["grade"] = "NOT_RUN: separate evaluator required"
    if out:
        _write_snapshot(out, result)
    world.close()
    return result


def _estimate_command(argv: list[str]) -> dict:
    parser = argparse.ArgumentParser(prog="reqsim estimate")
    parser.add_argument("--input", required=True, help="explicit JSON counts, dated prices and token envelopes")
    args = parser.parse_args(argv)
    from reqsim.runner.estimate import Price, estimate

    source = _read_json(args.input)
    required = {"episodes_by_model", "prices", "max_input_tokens", "max_output_tokens"}
    if not required <= source.keys() or set(source) - required - {"steps", "nondispatch_retries"}:
        raise ValueError("closed estimate input with explicit prices required")
    prices = {}
    for model, row in source["prices"].items():
        if set(row) != {"input_per_million", "output_per_million", "dated_snapshot"}:
            raise ValueError("each price requires decimal strings and a dated_snapshot")
        if any(not isinstance(row[k], str) for k in row):
            raise ValueError("price values must be explicit strings, never floating point")
        prices[model] = Price(Decimal(row["input_per_million"]), Decimal(row["output_per_million"]),
                              row["dated_snapshot"])
    return estimate(**{**source, "prices": prices})


def _validated_action(action: dict) -> dict:
    from reqsim.tools.api import parse_action

    parse_action(action)
    return action  # D4 expects the action, not parse_action's (tool, args) tuple.


def _run_command(argv: list[str]) -> dict:
    parser = argparse.ArgumentParser(prog="reqsim run")
    parser.add_argument("--sample-public-only", action="store_true", required=True,
                        help="authored public sample, ungraded; no private facts/broker")
    parser.add_argument("--data", required=True, help="explicit four-cell public projections JSON")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--schema", required=True, help="explicit public schema artifact")
    parser.add_argument("--matcher", required=True, help="explicit matcher/version artifact; not executed")
    parser.add_argument("--protocol", required=True)
    parser.add_argument("--provider", required=True, help="explicit replay or reference configuration JSON")
    parser.add_argument("--pins", required=True, help="six expected SHA256 hashes JSON")
    parser.add_argument("--agent", action="append", required=True,
                        choices=("literal", "ask_all_public", "random_edit", "replay"))
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", required=True, help="local campaign directory, outside OneDrive")
    args = parser.parse_args(argv)
    from reqsim.agents import create_reference
    from reqsim.controller.episode import compose_public_episode
    from reqsim.runner.grid import CELLS, make_schedule, run_grid
    from reqsim.runner.ledger import RecordOnlyLedger
    from reqsim.runner.model import ModelRunner
    from reqsim.runner.port import ModelRunnerAdapter, project_model_observation
    from reqsim.providers.mock import MockReplayProvider
    from reqsim.world.db import runtime_path

    # No cwd discovery or resource fallbacks. Pin the exact selected bytes.
    pins = _read_json(args.pins)
    for name in ("data", "prompt", "schema", "matcher", "provider", "protocol"):
        if pins.get(name + "_hash") != sha256(Path(getattr(args, name)).read_bytes()).hexdigest():
            raise ValueError(f"{name} hash mismatch; sample stopped")
    data = _read_json(args.data)
    if set(data) != {"scenarios"} or not isinstance(data["scenarios"], list) or not data["scenarios"]:
        raise ValueError("data must contain a nonempty scenarios list")
    # D1's boundary is lazy: unavailable schema source refuses execution.
    from reqsim.schemas.public import PublicScenario

    scenarios = {}
    for item in data["scenarios"]:
        if set(item) != {"scenario_id", "cells"} or set(item["cells"]) != set(CELLS):
            raise ValueError("each sample needs explicit projections for all four cells")
        identity = item["scenario_id"]
        if identity in scenarios:
            raise ValueError("duplicate public sample identity")
        projections = {cell: PublicScenario.model_validate(value).model_dump(mode="json")
                       for cell, value in item["cells"].items()}
        baseline = projections["HIDDEN_NOACCESS"]
        for cell, value in projections.items():
            if (value["scenario_id"] != identity or value["public"] != baseline["public"]
                    or value["register_before"] != baseline["register_before"]):
                raise ValueError("paired public bundle/register/identity must agree")
            if cell != "FULL" and value["ticket"] != baseline["ticket"]:
                raise ValueError("hidden-cell tickets must agree")
        scenarios[identity] = projections
    provider = _read_json(args.provider)
    if set(provider) != {"mode", "model", "outputs"} or provider["mode"] != "authored-replay":
        raise ValueError("only explicit authored-replay configuration is available; live dispatch refused")
    if not isinstance(provider["model"], str) or not provider["model"]:
        raise ValueError("nonempty replay model pin required")
    if not isinstance(provider["outputs"], list) or any(not isinstance(x, str) for x in provider["outputs"]):
        raise ValueError("replay outputs must be raw strings")
    prompt = Path(args.prompt).read_bytes().decode("utf-8")
    # World is fresh in memory per slot; attempt journals/campaign stay local.
    directory = Path(args.out).resolve()
    local_root = runtime_path("sample", "probe").parent.parent.resolve()
    if not directory.is_relative_to(local_root) or any("onedrive" in p.casefold() for p in directory.parts):
        raise ValueError("campaign output must be under LOCALAPPDATA/PortfolioBuilder/reqsim outside OneDrive")
    schedule = make_schedule(scenario_ids=list(scenarios), agent_ids=args.agent,
                             repeats=args.repeats, seed=args.seed)

    def episode_runner(slot):
        if slot.agent_id == "replay":
            journal = directory / "attempts" / (slot.slot_id + ".jsonl")
            if journal.exists():
                raise ValueError("existing attempt journal; reconcile before dispatch")
            runner = ModelRunnerAdapter(ModelRunner(
                provider=MockReplayProvider(provider["outputs"], model=provider["model"]),
                ledger=RecordOnlyLedger(journal), prompt=prompt,
                project_observation=project_model_observation, validate_action=_validated_action),
                model=provider["model"])
        else:
            runner = create_reference(slot.agent_id, seed=slot.seed)
        result = compose_public_episode(
            scenarios[slot.scenario_id][slot.cell], cell=slot.cell, runner=runner,
            public_spec={"trial_id": slot.trial_id, "seed": slot.seed,
                         "prompt_hash": pins["prompt_hash"], "schema_hash": pins["schema_hash"]})
        return {**result, "label": "SAMPLE / SIMULATED, not measured research",
                "grade": "NOT_RUN: separate trusted evaluator required"}

    result = run_grid(schedule=schedule, input_pins=pins, output_dir=directory, episode_runner=episode_runner)
    # Grid completeness is not research inference: this adapter has no grading
    # or trusted private stakeholder composition and cannot authorize inference.
    return {**result, "inference_allowed": False, "sample": True,
            "grade": "NOT_RUN", "label": "SAMPLE / SIMULATED, not measured research"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reqsim", description="Requirements discovery simulation (keyless SAMPLE runtime)")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="original public sample; no model or grade")
    demo.add_argument("--offline", action="store_true", required=True)
    demo.add_argument("--out", help="new immutable JSON file")
    replay = commands.add_parser("replay", help="verify deterministic exported event history")
    replay.add_argument("snapshot")
    export = commands.add_parser("export-final", help="verify and export immutable final JSON")
    export.add_argument("snapshot")
    export.add_argument("--out", required=True)
    # D2 owns parsing; dispatch actual D4 functions lazily.
    commands.add_parser("run", add_help=False)
    commands.add_parser("estimate", add_help=False)
    args, rest = parser.parse_known_args(argv)
    try:
        if args.command in {"run", "estimate"}:
            from reqsim.world.canonical import canonical_json
            result = _run_command(rest) if args.command == "run" else _estimate_command(rest)
            print(canonical_json(result))
            return 2 if result.get("status") == "HALTED_RECONCILIATION_REQUIRED" else 0
        if rest:
            parser.error("unrecognized arguments: " + " ".join(rest))
        from reqsim.world.canonical import canonical_json
        if args.command == "demo":
            print("SAMPLE / SIMULATED, not measured research")
            print(canonical_json(_demo(args.out)))
        else:
            snapshot = _read_json(args.snapshot)
            verified = _verify_export(snapshot)
            if args.command == "export-final":
                _write_snapshot(args.out, snapshot)
            print(canonical_json({"status": "verified", "result": verified}))
        return 0
    except (ValueError, OSError, TypeError, KeyError, ImportError, InvalidOperation) as exc:
        print(f"reqsim: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
