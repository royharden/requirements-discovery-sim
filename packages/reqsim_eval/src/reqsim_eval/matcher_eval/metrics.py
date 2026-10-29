"""Pure Table B aggregation with explicit undefined-denominator semantics.

Input row keys: question_id, category, gold_fact_ids, selected_fact_ids, role_id,
and optional label_disputes (nonnegative integer). Fact-id lists denote sets and
must not contain duplicates or more than two IDs. When ``fact_owners`` is given,
every selected unknown or wrong-owner fact is counted as an owner error. Missing
ownership metadata is UNKNOWN, rather than a fabricated zero-owner-error result.
No real dataset, floor result or measured number is supplied by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

FLOOR_LIMITS = {
    "recall_min": 0.85,
    "wrong_fact_max": 0.02,
    "gold_empty_false_reveal_max": 0.05,
}


def _ids(value: object, name: str) -> frozenset[str]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise ValueError(f"{name} must be a list of nonempty strings")
    result = frozenset(value)
    if len(result) != len(value) or len(result) > 2:
        raise ValueError(f"{name} must contain zero to two unique fact IDs")
    return result


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _ratio(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
        "status": "DEFINED" if denominator else "UNDEFINED",
    }


def _aggregate(rows: list[dict[str, Any]], owners_known: bool) -> dict[str, Any]:
    n = len(rows)
    tp = sum(row["tp"] for row in rows)
    fp = sum(row["fp"] for row in rows)
    fn = sum(row["fn"] for row in rows)
    gold_empty = sum(not row["gold"] for row in rows)
    gold_empty_reveals = sum(not row["gold"] and bool(row["selected"]) for row in rows)
    false_reveals = sum(row["fp"] > 0 for row in rows)
    abstentions = sum(not row["selected"] for row in rows)
    owner_errors = sum(row["owner_errors"] for row in rows) if owners_known else None
    rates = {
        "recall": _ratio(tp, tp + fn),
        "wrong_fact": _ratio(fp, tp + fp),
        "gold_empty_false_reveal": _ratio(gold_empty_reveals, gold_empty),
        "per_question_false_reveal": _ratio(false_reveals, n),
        "abstention": _ratio(abstentions, n),
    }
    checks = {
        "recall": None if rates["recall"]["value"] is None else (
            rates["recall"]["value"] >= FLOOR_LIMITS["recall_min"]
        ),
        "wrong_fact": None if rates["wrong_fact"]["value"] is None else (
            rates["wrong_fact"]["value"] <= FLOOR_LIMITS["wrong_fact_max"]
        ),
        "gold_empty_false_reveal": None if rates["gold_empty_false_reveal"]["value"] is None else (
            rates["gold_empty_false_reveal"]["value"]
            <= FLOOR_LIMITS["gold_empty_false_reveal_max"]
        ),
    }
    floor_status = (
        "FAIL" if any(value is False for value in checks.values()) else
        "UNDEFINED" if any(value is None for value in checks.values()) else "PASS"
    )
    return {
        "n": n,
        "gold_facts": tp + fn,
        "selected_facts": tp + fp,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "gold_nonempty_questions": n - gold_empty,
        "gold_empty_questions": gold_empty,
        "gold_empty_false_reveal_questions": gold_empty_reveals,
        "false_reveal_questions": false_reveals,
        "abstentions": abstentions,
        "owner_errors": owner_errors,
        "owner_error_questions": sum(row["owner_errors"] > 0 for row in rows) if owners_known else None,
        "owner_error_status": "MEASURED" if owners_known else "UNKNOWN",
        "label_disputes": sum(row["label_disputes"] for row in rows),
        "rates": rates,
        "floors": {"limits": dict(FLOOR_LIMITS), "checks": checks, "status": floor_status},
    }


def evaluate_questions(
    rows: Iterable[Mapping[str, Any]],
    *,
    matcher: str = "unspecified",
    split: str = "unspecified",
    fact_owners: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Aggregate authorized gold/selection rows; never infer missing gold as empty.

    A floor pass is an instrument result only, not custody/study acceptance. Input
    order is irrelevant to the aggregate; categories and per-question rows have
    stable ordering. Disputed labels stay in denominators and are counted.
    """
    _text(matcher, "matcher")
    _text(split, "split")
    if fact_owners is not None:
        for fact_id, owner in fact_owners.items():
            _text(fact_id, "fact owner key")
            _text(owner, "fact owner")
    prepared: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in rows:
        if not isinstance(raw, Mapping):
            raise ValueError("each question result must be an object")
        question_id = _text(raw.get("question_id"), "question_id")
        if question_id in seen:
            raise ValueError("duplicate question_id")
        seen.add(question_id)
        category = _text(raw.get("category"), "category")
        role_id = _text(raw.get("role_id"), "role_id")
        gold = _ids(raw.get("gold_fact_ids"), "gold_fact_ids")
        selected = _ids(raw.get("selected_fact_ids"), "selected_fact_ids")
        disputes = raw.get("label_disputes", 0)
        if type(disputes) is not int or disputes < 0:
            raise ValueError("label_disputes must be a nonnegative integer")
        prepared.append({
            "question_id": question_id,
            "category": category,
            "role_id": role_id,
            "gold": gold,
            "selected": selected,
            "tp": len(gold & selected),
            "fp": len(selected - gold),
            "fn": len(gold - selected),
            "owner_errors": sum(fact_owners.get(fact_id) != role_id for fact_id in selected)
            if fact_owners is not None else 0,
            "label_disputes": disputes,
        })
    categories = sorted({row["category"] for row in prepared})
    return {
        "schema_version": "matcher-evaluation-v1",
        "label": "matcher-mediated instrument diagnostic",
        "matcher": matcher,
        "split": split,
        "overall": _aggregate(prepared, fact_owners is not None),
        "by_category": {
            category: _aggregate([row for row in prepared if row["category"] == category], fact_owners is not None)
            for category in categories
        },
        "questions": [
            {
                "question_id": row["question_id"],
                "category": row["category"],
                "tp": row["tp"], "fp": row["fp"], "fn": row["fn"],
                "owner_errors": row["owner_errors"] if fact_owners is not None else None,
                "label_disputes": row["label_disputes"],
            }
            for row in sorted(prepared, key=lambda row: row["question_id"])
        ],
    }
