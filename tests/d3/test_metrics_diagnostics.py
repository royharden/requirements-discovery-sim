from copy import deepcopy

import pytest

from reqsim_eval.matcher_eval import evaluate_questions
from reqsim_eval.diagnostics import export_blind_relabel, import_blind_relabels, fixed_trajectory_substitution


def row(i, gold, selected):
    return dict(question_id=str(i), role_id="Finance", category="control", gold_fact_ids=gold, selected_fact_ids=selected)


def test_preregistered_worked_example():
    rows = [row(1, ["a"], ["a"]), row(2, ["a", "b"], ["a", "c"]), row(3, [], []), row(4, [], ["d"])]
    result = evaluate_questions(rows, fact_owners={"a": "Finance", "b": "Finance", "c": "Support"})
    overall = result["overall"]
    assert (overall["tp"], overall["fp"], overall["fn"]) == (2, 2, 1)
    assert {k: v["value"] for k, v in overall["rates"].items()} == pytest.approx(dict(recall=2/3, wrong_fact=.5, gold_empty_false_reveal=.5, per_question_false_reveal=.5, abstention=.25))
    assert overall["owner_errors"] == 2
    assert overall["floors"]["status"] == "FAIL"
    assert result == evaluate_questions(reversed(rows), fact_owners={"a": "Finance", "b": "Finance", "c": "Support"})


def test_zero_denominators_unknown_owner_and_exact_floor_boundaries():
    empty = evaluate_questions([])["overall"]
    assert empty["floors"]["status"] == "UNDEFINED"
    assert empty["owner_errors"] is None
    assert all(v["status"] == "UNDEFINED" and v["value"] is None for v in empty["rates"].values())
    # 98 true selections, 2 wrong selections, 20 gold-empty, 1 reveal: exact ceilings.
    rows = [row(i, ["a"], ["a"]) for i in range(98)]
    rows += [row(98, ["a"], ["b"]), row(99, [], ["b"])]
    rows += [row(i, [], []) for i in range(100, 119)]
    assert evaluate_questions(rows)["overall"]["floors"]["status"] == "PASS"
    rows[-1]["selected_fact_ids"] = ["b"]
    checks = evaluate_questions(rows)["overall"]["floors"]["checks"]
    assert checks == dict(recall=True, wrong_fact=False, gold_empty_false_reveal=False)
    boundary = [row(i, ["a"], ["a"] if i < 17 else []) for i in range(20)] + [row(20, [], [])]
    assert evaluate_questions(boundary)["overall"]["floors"]["checks"]["recall"] is True
    boundary[16]["selected_fact_ids"] = []
    assert evaluate_questions(boundary)["overall"]["floors"]["checks"]["recall"] is False


@pytest.mark.parametrize("mutation", [lambda r: r.pop("gold_fact_ids"), lambda r: r.update(selected_fact_ids=["a", "a"]), lambda r: r.update(gold_fact_ids=["a", "b", "c"]), lambda r: r.update(label_disputes=True)])
def test_bad_metric_rows_fail_closed(mutation):
    value = row(1, ["a"], [])
    mutation(value)
    with pytest.raises(ValueError):
        evaluate_questions([value])


def test_blind_relabel_complete_join_and_no_origin_leak():
    records = [dict(question_id="question-opaque", episode_id="episode-opaque", agent="agent-opaque", role_id="Finance", question="credit?", logical_turn=1, gold_fact_ids=["secret"], selected_fact_ids=["secret"])]
    worksheet, private = export_blind_relabel(records, shuffle_seed=22)
    assert set(worksheet["rows"][0]) == {"label_id", "role_id", "question", "logical_turn", "prior_questions"}
    assert "opaque" not in str(worksheet) and "secret" not in str(worksheet)
    labels = [dict(label_id=worksheet["rows"][0]["label_id"], gold_fact_ids=["a"], disputed=True)]
    joined = import_blind_relabels(worksheet, private, labels)
    assert joined[0]["question_id"] == "question-opaque" and joined[0]["label_disputes"] == 1
    for malformed in ([], labels * 2, [dict(label_id="extra", gold_fact_ids=[])]):
        with pytest.raises(ValueError):
            import_blind_relabels(worksheet, private, malformed)
    records[0]["prior_questions"] = ["agent-opaque says hello"]
    with pytest.raises(ValueError):
        export_blind_relabel(records, shuffle_seed=22)


def test_fixed_trajectory_preserves_late_disclosure_opportunity():
    rows = [dict(episode_id="ep", question_id="q1", logical_turn=1, gold_fact_ids=["a"], selected_fact_ids=[]), dict(episode_id="ep", question_id="q2", logical_turn=2, gold_fact_ids=["a", "b"], selected_fact_ids=["a"])]
    original = deepcopy(rows)
    result = fixed_trajectory_substitution(rows)
    assert rows == original and result["outcomes_adjusted"] is False
    assert result["adaptive_oracle"] == "NOT_RUN"
    assert result["episodes"][0]["facts_withheld_over_episode"] == ["b"]
    assert result["episodes"][0]["question_fact_withheld_opportunities"] == 2
    with pytest.raises(ValueError):
        fixed_trajectory_substitution(rows * 2)
