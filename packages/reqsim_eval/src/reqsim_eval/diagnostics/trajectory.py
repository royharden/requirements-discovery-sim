"""Fixed recorded-question disclosure substitution, never an adaptive rerun.

Rows require episode_id, question_id, logical_turn, gold_fact_ids and selected_fact_ids.
Gold must already reflect authored eligibility at that exact logical turn and owner.
The adapter does not evaluate hidden rules, alter final registers or regrade outcomes.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

LABEL = "restricted diagnostic, not an adaptive bound"


def _ids(value: object, name: str) -> frozenset[str]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise ValueError(f"{name} must be an explicit list")
    result = frozenset(value)
    if len(result) != len(value) or len(result) > 2:
        raise ValueError(f"{name} requires zero to two unique IDs")
    return result


def fixed_trajectory_substitution(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Return disclosure deltas on identical recorded questions with every row kept.

    Per-episode withheld facts are the union of eligible gold disclosures never
    observed anywhere in that recorded episode; also report the per-question FN
    count, since a late reveal does not erase an earlier withheld opportunity.
    Original outcomes remain immutable and unadjusted. Adaptive oracle = NOT_RUN.
    """
    prepared = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("each trajectory row must be an object")
        episode = row.get("episode_id")
        question = row.get("question_id")
        if not isinstance(episode, str) or not episode or not isinstance(question, str) or not question:
            raise ValueError("episode_id and question_id must be nonempty strings")
        identity = (episode, question)
        if identity in seen:
            raise ValueError("duplicate recorded question")
        seen.add(identity)
        turn = row.get("logical_turn")
        if type(turn) is not int or turn < 0:
            raise ValueError("logical_turn must be a nonnegative integer")
        gold = _ids(row.get("gold_fact_ids"), "gold_fact_ids")
        selected = _ids(row.get("selected_fact_ids"), "selected_fact_ids")
        prepared.append({
            "episode_id": episode,
            "question_id": question,
            "logical_turn": turn,
            "observed_fact_ids": sorted(selected),
            "gold_substituted_fact_ids": sorted(gold),
            "added_fact_ids": sorted(gold - selected),
            "removed_fact_ids": sorted(selected - gold),
            "disclosure_count_delta": len(gold) - len(selected),
        })
    prepared.sort(key=lambda row: (row["episode_id"], row["logical_turn"], row["question_id"]))
    episodes = []
    for episode in sorted({row["episode_id"] for row in prepared}):
        questions = [row for row in prepared if row["episode_id"] == episode]
        observed = {fact for row in questions for fact in row["observed_fact_ids"]}
        gold = {fact for row in questions for fact in row["gold_substituted_fact_ids"]}
        episodes.append({
            "episode_id": episode,
            "recorded_questions": len(questions),
            "observed_unique_disclosures": len(observed),
            "gold_unique_disclosures": len(gold),
            "facts_withheld_over_episode": sorted(gold - observed),
            "question_fact_withheld_opportunities": sum(len(row["added_fact_ids"]) for row in questions),
            "question_fact_wrong_reveals": sum(len(row["removed_fact_ids"]) for row in questions),
        })
    return {
        "schema_version": "fixed-trajectory-diagnostic-v1",
        "label": LABEL,
        "matcher_dependent": True,
        "adaptive_oracle": "NOT_RUN",
        "outcomes_adjusted": False,
        "questions": prepared,
        "episodes": episodes,
    }
