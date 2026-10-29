from copy import deepcopy
from decimal import localcontext, ROUND_DOWN
import json
from pathlib import Path

import pytest

from reqsim_eval.integrity import build_manifest, verify_manifest, manifest_json, load_manifest, ManifestError
from reqsim_eval.report import grid_report_bundle, render_reports, write_reports, check_readme_numbers, load_export
from reqsim_eval.report.render import ReportInputError
from reqsim_eval.matcher_eval import evaluate_questions


def bundle():
    return dict(sample=True, schedule=[dict(slot_id="one", agent="literal", cell="FULL"), dict(slot_id="two", agent="literal", cell="FULL")], episodes=[dict(slot_id="one", status="submitted", clean_success=True, attempts=[dict(attempt_id="a", cost_usd=".1"), dict(attempt_id="b", cost_usd=".2")], events=[dict(tool="ask", text='<script>alert("x")</script> | [link](javascript:bad)', logical_turn=1)]), dict(slot_id="two", status="failed", clean_success=False, attempts=[dict(attempt_id="c", cost_usd=".4")], failures=[dict(code="F13", detail="<img src=x onerror=bad>")])], outcomes=[dict(agent="literal", cell="FULL", total_usd="0", cost_per_clean_success_usd="0")])


def test_report_determinism_escape_failure_costs_and_roundtrip(tmp_path):
    source = bundle()
    original = deepcopy(source)
    artifacts = render_reports(source)
    assert source == original
    assert artifacts == render_reports(dict(reversed(list(source.items()))))
    records = [json.loads(line) for line in artifacts.jsonl.splitlines()]
    assert records[0]["outcomes"][0]["total_usd"] == "0.7"
    assert records[0]["outcomes"][0]["cost_per_clean_success_usd"] == "0.7"
    assert "<script>" not in artifacts.html and "&lt;script&gt;" in artifacts.html
    assert "<img src=x" not in artifacts.html
    assert "F13" in artifacts.markdown and "failed" in artifacts.markdown
    paths = write_reports(artifacts, tmp_path / "first")
    paths2 = write_reports(render_reports(source), tmp_path / "second")
    assert [p.read_bytes() for p in paths] == [p.read_bytes() for p in paths2]
    with pytest.raises(FileExistsError):
        write_reports(artifacts, tmp_path / "first")
    frozen = tmp_path / "input.json"
    frozen.write_text(json.dumps(source), encoding="utf-8")
    assert render_reports(load_export(frozen)) == artifacts


def test_decimal_context_independence_and_repeating_quotient():
    source = bundle()
    source["episodes"] = [dict(slot_id=str(i), status="submitted", clean_success=True, attempts=[dict(attempt_id=str(i), cost_usd="1" if i == 0 else "0")]) for i in range(3)]
    source["schedule"] = [dict(slot_id=str(i), agent="literal", cell="FULL") for i in range(3)]
    baseline = render_reports(source)
    with localcontext() as context:
        context.prec = 2
        context.rounding = ROUND_DOWN
        context.Emax = 2
        context.Emin = -2
        for signal in context.traps:
            context.traps[signal] = True
        assert render_reports(source) == baseline
    outcome = json.loads(baseline.jsonl.splitlines()[0])["outcomes"][0]
    assert outcome["total_usd"] == "1"
    assert outcome["cost_per_clean_success_usd"] == "0." + "3" * 34


@pytest.mark.parametrize("cost", [None, "UNKNOWN"])
def test_unknown_failed_attempt_and_zero_success_denominator(cost):
    source = bundle()
    source["episodes"][1]["attempts"][0]["cost_usd"] = cost
    records = [json.loads(line) for line in render_reports(source).jsonl.splitlines()]
    assert records[0]["outcomes"][0]["total_usd"] is None
    assert records[0]["outcomes"][0]["cost_per_clean_success_usd"] is None
    for episode in source["episodes"]:
        episode["clean_success"] = False
    assert json.loads(render_reports(source).jsonl.splitlines()[0])["outcomes"][0]["cost_per_clean_success_usd"] == "UNDEFINED"


def test_missing_slot_preserved_and_inference_suppressed():
    source = bundle()
    source["episodes"].pop()
    source["outcomes"][0].update(paired_delta_vs_noaccess=.7, paired_delta_ci95=[.6, .8])
    artifacts = render_reports(source)
    records = [json.loads(line) for line in artifacts.jsonl.splitlines()]
    assert len(records) == 2 and records[1]["status"] == "MISSING"
    assert records[0]["outcomes"][0]["paired_delta_vs_noaccess"] == "SUPPRESSED_MISSING_SLOT"
    assert records[0]["outcomes"][0]["total_usd"] is None
    assert "MISSING_SLOT" in artifacts.html


@pytest.mark.parametrize("sample", [True, False])
def test_sample_producer_flags_cannot_grant_study_inference(sample):
    """INT baseline smoke: SAMPLE completion was displayed as inference allowed."""
    source = bundle()
    source["sample"] = sample
    source["outcomes"][0].update(inference_allowed=True, inference_status="ALLOWED_BY_PRODUCER", paired_delta_vs_noaccess=.25, paired_delta_ci95=[.1, .4])
    source["comparisons"] = [dict(agent_id="literal", left_cell="FULL", right_cell="HIDDEN_NOACCESS", direction="left_minus_right", mean_delta=.25, percentile_interval=[.1, .4], interval_excludes_zero=True, inference_allowed=True)]
    original = deepcopy(source)
    artifacts = render_reports(source)
    assert source == original
    record = json.loads(artifacts.jsonl.splitlines()[0])
    outcome, comparison = record["outcomes"][0], record["comparisons"][0]
    if sample:
        assert outcome["inference_allowed"] is False
        assert outcome["inference_status"] == "SAMPLE_DESCRIPTIVE_ONLY"
        assert outcome["paired_delta_vs_noaccess"] == "SUPPRESSED_SAMPLE_DESCRIPTIVE_ONLY"
        assert outcome["paired_delta_ci95"] == "SUPPRESSED_SAMPLE_DESCRIPTIVE_ONLY"
        assert comparison["inference_allowed"] is False
        assert comparison["mean_delta"] is None and comparison["percentile_interval"] is None
        assert comparison["interval_excludes_zero"] is None
        assert record["interpretation"] == "descriptive_only" and record["admission"] == "PENDING"
        assert "ALLOWED_BY_PRODUCER" not in artifacts.html
        assert r"SAMPLE\_DESCRIPTIVE\_ONLY" in artifacts.markdown
    else:
        # A producer assertion is preserved as testimony, never admission by renderer.
        assert outcome["inference_status"] == "ALLOWED_BY_PRODUCER"
        assert comparison["inference_allowed"] is True
        assert record["admission"] == "NOT_ASSESSED_BY_REPORTER"


def test_actual_sample_campaign_report_is_descriptive_only(tmp_path):
    """Exercise the baseline observation through real grader/grid/report seams."""
    from reqsim_eval.runner.campaign import run_sample_campaign

    root = Path(__file__).resolve().parents[2]
    output = tmp_path / "campaign"
    summary = run_sample_campaign(sample_paths=[root / "data/public/samples/sample-01.json"], output_dir=output, prompt_path=root / "prompts/model-v1.md", schema_path=root / "packages/reqsim/src/reqsim/schemas/public.schema.json", protocol_path=root / "eval/protocol.yaml", agent_ids=["literal"])
    assert summary["complete"] is True and summary["planned"] == summary["scored"] == 4
    assert summary["admission"] == "PENDING"
    records = [json.loads(line) for line in (output / "reports/results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(records) == 4
    for record in records:
        assert record["admission"] == "PENDING" and record["interpretation"] == "descriptive_only"
        assert record["outcomes"]
        assert all(row["inference_allowed"] is False for row in record["outcomes"])
        assert all(row["inference_allowed"] is False for row in record["comparisons"])
    frozen = load_export(output / "sample-report-bundle.json")
    regenerated = render_reports(frozen)
    assert regenerated.jsonl == (output / "reports/results.jsonl").read_text(encoding="utf-8")
    assert regenerated.markdown == (output / "reports/results.md").read_text(encoding="utf-8")
    assert regenerated.html == (output / "reports/index.html").read_text(encoding="utf-8")
    assert "ALLOWED_BY_PRODUCER" not in regenerated.html


@pytest.mark.parametrize("mutation", [lambda b: b["episodes"].append(deepcopy(b["episodes"][0])), lambda b: b["episodes"][0].update(slot_id="unscheduled"), lambda b: b["episodes"][1]["attempts"][0].update(attempt_id="a"), lambda b: b["episodes"][0]["attempts"][0].update(cost_usd="NaN"), lambda b: b.update(input_hashes={"data": "wrong"}), lambda b: b.update(sample=False) or b["episodes"][0].update(sample=True)])
def test_bad_report_evidence_rejected(mutation):
    source = bundle()
    mutation(source)
    with pytest.raises(ReportInputError):
        render_reports(source)


def test_matcher_denominators_and_readme_controls():
    source = bundle()
    source["matcher"] = evaluate_questions([])
    assert "UNDEFINED" in render_reports(source).html
    source["matcher"]["overall"]["rates"]["recall"]["value"] = 0
    with pytest.raises(ReportInputError):
        render_reports(source)
    assert check_readme_numbers("<!-- reqsim-number:n=3 -->", {"n": "3"}) == ()
    assert check_readme_numbers("<!-- reqsim-number:n=2 -->", {"n": "3"}) == ("NUMBER_MISMATCH:n",)
    assert check_readme_numbers("", {"n": "3"}) == ("MISSING_METRIC:n",)
    assert check_readme_numbers("<!-- reqsim-number:n=3 -->" * 2, {"n": "3"}) == ("DUPLICATE_METRIC:n",)


def test_real_grid_adapter_incomplete_and_conflicting_attempts(tmp_path):
    from reqsim.runner.grid import make_schedule, run_grid, REQUIRED_PINS

    slots = make_schedule(scenario_ids=["sample"], agent_ids=["literal"], repeats=1, seed=1)
    pins = {name: "a" * 64 for name in REQUIRED_PINS}
    grid = run_grid(schedule=slots, output_dir=tmp_path / "grid", input_pins=pins, episode_runner=lambda slot: dict(status="submitted", clean_success=True, events=[]))
    trial = slots[0].trial_id
    source = grid_report_bundle(grid, sample=True, input_hashes=pins, attempts=[dict(trial_id=trial, attempt_id="attempt", cost_usd="0")])
    record = next(json.loads(line) for line in render_reports(source).jsonl.splitlines() if json.loads(line)["slot_id"] == trial)
    assert record["status"] == "submitted" and record["attempt_ids"] == ["attempt"]
    assert record["total_usd"] == "0"
    bad = deepcopy(grid)
    bad["rows"][0]["status"] = "pending"
    with pytest.raises(ReportInputError):
        grid_report_bundle(bad, sample=True, input_hashes={}, attempts=[dict(trial_id=trial, attempt_id="attempt", cost_usd=None)])


def test_manifest_missing_extra_flipped_bytes_and_malformed(tmp_path):
    root = tmp_path / "bundle"
    root.mkdir()
    (root / "original").write_bytes(b"abc")
    (root / "deleted").write_bytes(b"def")
    manifest = build_manifest(root)
    (root / "MANIFEST.sha256").write_text(manifest_json(manifest), encoding="utf-8")
    assert verify_manifest(root, load_manifest(root / "MANIFEST.sha256")).ok
    (root / "original").write_bytes(b"abd")
    (root / "deleted").unlink()  # This test owns all files in its temporary directory.
    (root / "extra").write_bytes(b"extra")
    result = verify_manifest(root, manifest)
    assert not result.ok
    assert {(i.code, i.path) for i in result.issues} == {("MISSING_FILE", "deleted"), ("EXTRA_FILE", "extra"), ("HASH_MISMATCH", "original")}
    for name in ("../escape", "C:/escape", "a\\b", "/absolute", "a/./b"):
        with pytest.raises(ManifestError):
            verify_manifest(root, dict(version="reqsim-sha256-v1", files={name: "a" * 64}))
    duplicate = root / "duplicate.json"
    duplicate.write_text('{"version":"reqsim-sha256-v1","files":{"a":"x","a":"y"}}', encoding="utf-8")
    with pytest.raises(ManifestError):
        load_manifest(duplicate)
