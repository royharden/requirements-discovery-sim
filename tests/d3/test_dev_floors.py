"""Regressions on unchanged authored DEV; these are not sealed-set claims."""
import importlib.util
from pathlib import Path


def test_authored_dev_floor_and_false_reveal_regression():
    path = Path(__file__).with_name("measure_dev.py")
    spec = importlib.util.spec_from_file_location("d3_measure_dev", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.measure(path.resolve().parents[2])
    for name, tp, fn in (("bm25", 86, 12), ("keyword", 88, 10)):
        metrics = result["matchers"][name]["metrics"]
        overall = metrics["overall"]
        assert (overall["n"], overall["gold_facts"], overall["tp"], overall["fp"], overall["fn"]) == (145, 98, tp, 0, fn)
        assert overall["floors"]["status"] == "PASS"
        assert overall["gold_empty_questions"] == 48
        assert overall["gold_empty_false_reveal_questions"] == 0
        assert overall["owner_errors"] == 0
        # Before repair generic overlap revealed distractor/other-owner-topic facts
        # for follow-ups and restaurant questions. Preserve every authored row.
        assert metrics["by_category"]["off_topic"]["fp"] == 0
        assert metrics["by_category"]["follow_up"]["fp"] == 0
        assert len(metrics["questions"]) == 145
        two_fact = next(q for q in result["matchers"][name]["diagnostic"]["questions"] if q["question_id"] == "dev-skip-a-q13")
        assert two_fact["observed_fact_ids"] == two_fact["gold_substituted_fact_ids"] == ["dev-skip-a-notice", "dev-skip-a-ops"]
