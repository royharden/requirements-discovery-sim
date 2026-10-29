"""Public synthetic SAMPLE journey and partial-output preservation controls."""

import json
from pathlib import Path

import pytest

from reqsim_eval.runner.campaign import run_sample_campaign

ROOT = Path(__file__).resolve().parents[2]


def inputs(output):
    return dict(sample_paths=[ROOT / "data/public/samples/sample-01.json"], output_dir=output,
                prompt_path=ROOT / "prompts/model-v1.md",
                schema_path=ROOT / "packages/reqsim/src/reqsim/schemas/public.schema.json",
                protocol_path=ROOT / "eval/protocol.yaml", agent_ids=["literal"])


def test_sample_campaign_real_join_and_rerun_refusal(tmp_path):
    result = run_sample_campaign(**inputs(tmp_path / "campaign"))
    assert result["complete"] and result["planned"] == result["scored"] == 4
    assert result["admission"] == "PENDING" and result["interpretation"] == "descriptive_only"
    directory = tmp_path / "campaign"
    grid = json.loads((directory / "sample-grid.json").read_text())["grid"]
    assert {row["cell"] for row in grid["rows"]} == {"FULL", "HIDDEN_NOACCESS", "ACCESS_FREE", "ACCESS_GATED"}
    assert all(row["result"]["integrity_ok"] for row in grid["rows"])
    assert all(row["result"]["cost_usd"] is None for row in grid["rows"])
    before = {str(path.relative_to(directory)): path.read_bytes() for path in directory.rglob("*") if path.is_file()}
    with pytest.raises(FileExistsError):
        run_sample_campaign(**inputs(directory))
    assert before == {str(path.relative_to(directory)): path.read_bytes() for path in directory.rglob("*") if path.is_file()}


def test_reporting_failure_preserves_grid_grades_and_blocks_redispatch(tmp_path, monkeypatch):
    # what_bug_this_catches: optional rendering failure erasing successful or aborted final-state evidence.
    import reqsim_eval.report

    def fail(*args, **kwargs):
        raise ValueError("simulated report failure")

    monkeypatch.setattr(reqsim_eval.report, "render_reports", fail)
    directory = tmp_path / "partial"
    with pytest.raises(ValueError, match="simulated report failure"):
        run_sample_campaign(**inputs(directory))
    assert (directory / "sample-grid.json").exists() and (directory / "sample-grades.json").exists()
    journal = directory / "internal-sample-grid/slots.jsonl"
    before = journal.read_bytes()
    assert len(before.splitlines()) == 8
    assert not (directory / "sample-summary.json").exists()
    with pytest.raises(FileExistsError):
        run_sample_campaign(**inputs(directory))
    assert journal.read_bytes() == before


@pytest.mark.parametrize("change", ["mutated", "missing-prompt", "oracle", "duplicate", "bad-repeats"])
def test_campaign_bad_inputs_refuse_before_creating_output(tmp_path, change):
    args = inputs(tmp_path / "must-not-exist")
    if change == "mutated":
        document = json.loads(args["sample_paths"][0].read_text())
        document["ticket"] = "changed public sample"
        alternate = tmp_path / "sample-01.json"
        alternate.write_text(json.dumps(document), encoding="utf-8")
        args["sample_paths"] = [alternate]
    elif change == "missing-prompt":
        args["prompt_path"] = tmp_path / "missing.md"
    elif change == "oracle":
        args["agent_ids"] = ["oracle"]
    elif change == "duplicate":
        args["sample_paths"] *= 2
    else:
        args["repeats"] = True
    with pytest.raises((ValueError, FileNotFoundError)):
        run_sample_campaign(**args)
    assert not Path(args["output_dir"]).exists()
