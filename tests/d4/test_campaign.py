"""Public synthetic SAMPLE journey and partial-output preservation controls."""

import json
from dataclasses import replace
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
    assert result["runtime_validation"] == "KEYLESS_SAMPLE_EXECUTION"
    assert result["status"] == "COMPLETE_SAMPLE_DESCRIPTIVE"
    directory = tmp_path / "campaign"
    grid = json.loads((directory / "sample-grid.json").read_text())["grid"]
    assert {row["cell"] for row in grid["rows"]} == {"FULL", "HIDDEN_NOACCESS", "ACCESS_FREE", "ACCESS_GATED"}
    assert all(row["result"]["integrity_ok"] for row in grid["rows"])
    assert all(row["result"]["cost_usd"] is None for row in grid["rows"])
    before = {str(path.relative_to(directory)): path.read_bytes() for path in directory.rglob("*") if path.is_file()}
    with pytest.raises(FileExistsError):
        run_sample_campaign(**inputs(directory))
    assert before == {str(path.relative_to(directory)): path.read_bytes() for path in directory.rglob("*") if path.is_file()}


@pytest.mark.parametrize("corrupt_grade", [False, True])
def test_sample_inference_flags_are_descriptive_and_never_admit_gates(tmp_path, monkeypatch, corrupt_grade):
    # what_bug_this_catches: producer completeness flags mistaken for SAMPLE study/gate admission.
    import reqsim_eval.runner.adapters as adapters

    original_grade_row = adapters.grade_row

    def grade_row(*args, **kwargs):
        row = original_grade_row(*args, **kwargs)
        return replace(row, integrity_ok=False) if corrupt_grade else row

    monkeypatch.setattr(adapters, "grade_row", grade_row)
    directory = tmp_path / "sample-semantics"
    result = run_sample_campaign(**inputs(directory))
    assert result["complete"] is (not corrupt_grade)
    assert result["status"] == ("HALTED_OR_UNSCORED_SAMPLE" if corrupt_grade else "COMPLETE_SAMPLE_DESCRIPTIVE")
    for name in ("inputs", "grid", "grades", "metrics", "report-bundle", "summary"):
        envelope = json.loads((directory / f"sample-{name}.json").read_text())
        assert envelope["sample"] is True
        assert envelope["admission"] == "PENDING"
        assert envelope["interpretation"] == "descriptive_only"
        assert envelope["runtime_validation"] == "KEYLESS_SAMPLE_EXECUTION"
        assert envelope["label"] == "SAMPLE / SIMULATED - keyless execution - descriptive only"
    bundle = json.loads((directory / "sample-report-bundle.json").read_text())
    metrics = json.loads((directory / "sample-metrics.json").read_text())
    assert all(pair["interpretation"] == "descriptive_only" for pair in metrics["comparisons"])
    assert all(pair["inference_allowed"] is (not corrupt_grade) for pair in metrics["comparisons"])
    expected_status = "SUPPRESSED_BY_PRODUCER" if corrupt_grade else "ALLOWED_BY_PRODUCER"
    assert all(row["inference_status"] == expected_status for row in bundle["outcomes"])
    assert all(row["total_cost_usd"] is None for row in metrics["outcomes"])
    # Grid completion only means every scheduled callback returned a final state.
    grid = json.loads((directory / "sample-grid.json").read_text())["grid"]
    assert grid["inference_allowed"] is True and grid["runtime_validation"] == "NOT_ASSERTED"
    assert all(row["result"]["admission"] == "PENDING" for row in grid["rows"])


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
