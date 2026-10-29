"""Full-slot recovery and hand-computed paired/stratified controls."""

from dataclasses import asdict, replace
from decimal import Inexact, Rounded, localcontext
from random import Random

import pytest

from reqsim.runner.grid import REQUIRED_PINS, make_schedule, run_grid
from reqsim_eval.metrics import GradeRow, ScheduledSlot, paired_comparison, summarize
from reqsim_eval.metrics.bootstrap import stratified_interval
from reqsim_eval.runner.metrics import aggregate

PINS = {key: "a" * 64 for key in REQUIRED_PINS}


def test_grid_complete_resume_never_dispatches_again(tmp_path):
    schedule = make_schedule(scenario_ids=["s"], agent_ids=["a"], repeats=2, seed=22)
    called = []

    def episode(slot):
        called.append(slot.slot_id)
        return {"status": "aborted", "cost_usd": None}

    first = run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path, episode_runner=episode)
    assert len(first["rows"]) == 8 and len(called) == 8
    assert first["inference_allowed"]  # Grid completeness, not successful task outcomes.
    assert all(row["result"]["status"] == "aborted" for row in first["rows"])
    second = run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path, episode_runner=episode)
    assert second == first and len(called) == 8
    with pytest.raises(ValueError, match="mismatch"):
        run_grid(schedule=schedule, input_pins={**PINS, "prompt_hash": "b" * 64},
                 output_dir=tmp_path, episode_runner=episode)


@pytest.mark.parametrize("hard_crash", [False, True])
def test_grid_partial_crash_halts_without_resend_preserving_denominators(tmp_path, hard_crash):
    # what_bug_this_catches: unscored/pending slots dropped, or crash-started slots redispatched.
    schedule = make_schedule(scenario_ids=["s"], agent_ids=["a"], repeats=1, seed=22)
    called = []

    def fail(slot):
        called.append(slot.slot_id)
        if hard_crash:
            raise KeyboardInterrupt("simulated process termination")
        raise RuntimeError("simulated dispatch failure")

    if hard_crash:
        with pytest.raises(KeyboardInterrupt):
            run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path, episode_runner=fail)
    else:
        result = run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path, episode_runner=fail)
        assert result["rows"][0]["status"] == "unscored"
    before = (tmp_path / "slots.jsonl").read_bytes()
    recovered = run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path, episode_runner=fail)
    assert len(called) == 1 and recovered["planned"] == 4
    assert not recovered["inference_allowed"] and len(recovered["ambiguous_slots"]) == 1
    assert sum(row["status"] == "pending" for row in recovered["rows"]) == 3
    assert before == (tmp_path / "slots.jsonl").read_bytes()


def test_incomplete_axes_and_unpaired_seed_refuse_before_output(tmp_path):
    schedule = make_schedule(scenario_ids=["s"], agent_ids=["a"], repeats=1, seed=22)
    for invalid in (schedule[:-1], (replace(schedule[0], seed=0), *schedule[1:])):
        with pytest.raises(ValueError):
            run_grid(schedule=invalid, input_pins=PINS, output_dir=tmp_path / "unused", episode_runner=lambda _: {})
    assert not (tmp_path / "unused").exists()


def matrix():
    slots, rows = [], []
    # Two positive scenarios: deltas -1 and 0, mean -0.5. Zero-binding guard is excluded only from primary.
    for scenario, binding, misses in (("one", 2, (0, 2)), ("two", 2, (1, 1)), ("zero", 0, (0, 0))):
        for cell, count in zip(("ACCESS_FREE", "HIDDEN_NOACCESS"), misses):
            for repeat in range(2):
                identity = f"{scenario}:{cell}:{repeat}"
                slots.append(ScheduledSlot(identity, scenario, "family", "a", cell, repeat, repeat, binding, PINS))
                rows.append(GradeRow(identity, "submitted", count, True, 0, 0, 0, True, True, PINS))
    return slots, rows


def test_paired_matrix_zero_hidden_unknown_cost_missing_and_corrupt():
    slots, rows = matrix()
    comparison = paired_comparison(slots, rows, agent_id="a")
    assert comparison["inference_allowed"] and comparison["mean_delta"] == -0.5
    assert comparison["interpretation"] == "descriptive_only"
    assert [row["delta"] for row in comparison["scenario_deltas"]] == [-1, 0]
    assert comparison["percentile_interval"] == [-1, 0]
    summaries = summarize(slots, rows)
    left = next(row for row in summaries if row["cell"] == "ACCESS_FREE")
    assert left["miss_rate"] == 0.25 and left["planned"] == 6 and left["primary_positive_scenarios"] == 2
    assert left["total_cost_usd"] is None and left["clean_success_rate"] == 2 / 3
    missing = paired_comparison(slots, rows[:-1], agent_id="a")
    assert not missing["inference_allowed"] and missing["mean_delta"] is None
    assert missing["interpretation"] == "descriptive_only"
    corrupt = [replace(rows[0], input_hashes={"wrong": "pin"}), *rows[1:]]
    assert not paired_comparison(slots, corrupt, agent_id="a")["inference_allowed"]
    with pytest.raises(ValueError, match="duplicate"):
        summarize(slots, [*rows, rows[0]])
    aggregated = aggregate({"slots": [asdict(slot) for slot in slots], "grades": [asdict(row) for row in rows]})
    assert aggregated["interpretation"] == "descriptive_only; no study or admission acceptance implied"
    assert all(pair["interpretation"] == "descriptive_only" for pair in aggregated["comparisons"])


def test_bootstrap_independent_reference_fixed_family_sizes():
    families = {"a": [-1.0, 0.0], "b": [0.5]}
    rng = Random(2201)
    # Independent control uses integer category draws, not production rng.choice or percentile helper.
    draws = sorted((families["a"][rng.randrange(2)] + families["a"][rng.randrange(2)] + 0.5) / 3
                   for _ in range(10000))
    expected = []
    for fraction in (0.025, 0.975):
        location = 9999 * fraction
        low = int(location)
        expected.append(draws[low] + (draws[low + 1] - draws[low]) * (location - low))
    assert stratified_interval(families, seed=2201) == expected
    assert stratified_interval({"a": [0.25], "b": [-0.75]}, seed=1) == [-0.25, -0.25]
    with pytest.raises(ValueError):
        stratified_interval({"a": [float("nan")]}, seed=1)


@pytest.mark.parametrize("payload", ['{"score":NaN}', '{"score":1e999}', '{"score":Infinity}',
                                     '{"score":1,"score":2}'])
def test_resumed_grid_rejects_nonfinite_or_ambiguous_json(tmp_path, payload):
    # what_bug_this_catches: completed result passes resume after finite-JSON corruption.
    schedule = make_schedule(scenario_ids=["s"], agent_ids=["a"], repeats=1, seed=22)
    run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path, episode_runner=lambda _: {"score": 0})
    path = tmp_path / "slots.jsonl"
    raw = path.read_text(encoding="utf-8").replace('{"score":0}', payload)
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        run_grid(schedule=schedule, input_pins=PINS, output_dir=tmp_path,
                 episode_runner=lambda _: pytest.fail("corrupt resume dispatched"))


def test_known_cost_metrics_ignore_ambient_decimal_context():
    slots, rows = matrix()
    rows = [replace(row, cost_usd="1.25") for row in rows]
    expected = summarize(slots, rows)
    assert all(row["total_cost_usd"] == "7.50" for row in expected)
    with localcontext() as context:
        context.prec = 2
        context.traps[Inexact] = context.traps[Rounded] = True
        assert summarize(slots, rows) == expected
