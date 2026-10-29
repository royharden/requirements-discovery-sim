"""Blind worksheets with an explicit allowlist and a separate private join map.

Export inputs have question_id, episode_id, role_id, question, logical_turn,
optional prior_questions (strings), and optional origin metadata. Only the public
allowlist below leaves the evaluator. Metadata is never recursively copied.
Known origin identifiers embedded in free text cause refusal rather than an
unreliable redaction. This is operational blinding, not semantic anonymity.
Caller must keep the shuffle seed and private mapping away from the labeler.
No held-out data is bundled, read, generated or accessed by these functions.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import random
from typing import Any

_ORIGIN_KEYS = (
    "question_id", "episode_id", "trial_id", "scenario_id", "arm_id", "arm",
    "cell", "agent_id", "agent", "model_id", "provider_id",
)
_PUBLIC_KEYS = {"label_id", "role_id", "question", "logical_turn", "prior_questions"}


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _facts(value: object) -> list[str]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise ValueError("gold_fact_ids must be an explicit list")
    if len(set(value)) != len(value) or len(value) > 2:
        raise ValueError("gold_fact_ids requires zero to two unique IDs")
    return sorted(value)


def export_blind_relabel(
    records: Iterable[Mapping[str, Any]],
    *,
    shuffle_seed: int,
    forbidden_identifiers: Iterable[str] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (public worksheet, PRIVATE origin map); neither is written to disk.

    Unknown metadata, selections, gold, replies and costs cannot cross the public
    allowlist. Each record gets a new opaque positional label after shuffling;
    source ordering is first canonicalized by question_id. Repeated input with the
    same private seed gives identical output. Keep duplicate textual questions as
    separate records so no scheduled question disappears from later denominators.
    """
    if type(shuffle_seed) is not int:
        raise ValueError("shuffle_seed must be an integer")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    forbidden = {_text(value, "forbidden identifier") for value in forbidden_identifiers}
    for record in records:
        if not isinstance(record, Mapping):
            raise ValueError("each relabel record must be an object")
        question_id = _text(record.get("question_id"), "question_id")
        if question_id in seen:
            raise ValueError("duplicate question_id")
        seen.add(question_id)
        _text(record.get("episode_id"), "episode_id")
        role_id = _text(record.get("role_id"), "role_id")
        question = _text(record.get("question"), "question")
        turn = record.get("logical_turn")
        if type(turn) is not int or turn < 0:
            raise ValueError("logical_turn must be a nonnegative integer")
        prior = record.get("prior_questions", [])
        if not isinstance(prior, (list, tuple)):
            raise ValueError("prior_questions must be a list")
        prior = [_text(value, "prior question") for value in prior]
        origin = {}
        for key in _ORIGIN_KEYS:
            if key in record:
                origin[key] = _text(record[key], key)
                forbidden.add(origin[key])
        rows.append({
            "origin": origin,
            "public": {
                "role_id": role_id,
                "question": question,
                "logical_turn": turn,
                "prior_questions": prior,
            },
        })
    # Apply every known origin ID to every public row, including historical text.
    # Refusal is conservative: short IDs can also make benign text unexportable.
    for row in rows:
        public = row["public"]
        text_values = [public["role_id"], public["question"], *public["prior_questions"]]
        if any(identifier.casefold() in value.casefold()
               for identifier in forbidden for value in text_values):
            raise ValueError("public question content contains a forbidden origin identifier")
    rows.sort(key=lambda row: row["origin"]["question_id"])
    random.Random(shuffle_seed).shuffle(rows)
    public_rows = []
    origins = {}
    for index, row in enumerate(rows, start=1):
        label_id = f"label-{index:06d}"
        public_rows.append({"label_id": label_id, **row["public"]})
        origins[label_id] = row["origin"]
    return (
        {"schema_version": "blind-relabel-v1", "rows": public_rows},
        {"schema_version": "blind-relabel-private-v1", "origins": origins},
    )


def import_blind_relabels(
    worksheet: Mapping[str, Any],
    private_mapping: Mapping[str, Any],
    labels: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Join a complete exact label set; reject missing/extra/duplicate labels.

    Each label has exactly label_id, gold_fact_ids and optional disputed (bool).
    Returns evaluator-only rows with private origin IDs. The returned rows must
    never be copied into public runner observations or a blind worksheet.
    """
    if set(worksheet) != {"schema_version", "rows"} or worksheet.get("schema_version") != "blind-relabel-v1":
        raise ValueError("invalid public worksheet schema")
    if set(private_mapping) != {"schema_version", "origins"} or private_mapping.get("schema_version") != "blind-relabel-private-v1":
        raise ValueError("invalid private mapping schema")
    raw_rows = worksheet.get("rows")
    origins = private_mapping.get("origins")
    if not isinstance(raw_rows, list) or not isinstance(origins, Mapping):
        raise ValueError("invalid relabel container")
    public_rows = {}
    for row in raw_rows:
        if not isinstance(row, Mapping) or set(row) != _PUBLIC_KEYS:
            raise ValueError("invalid public worksheet row")
        label_id = _text(row.get("label_id"), "label_id")
        if label_id in public_rows:
            raise ValueError("duplicate worksheet label_id")
        _text(row.get("role_id"), "role_id")
        _text(row.get("question"), "question")
        if type(row.get("logical_turn")) is not int or row["logical_turn"] < 0:
            raise ValueError("invalid worksheet logical_turn")
        prior = row.get("prior_questions")
        if not isinstance(prior, list):
            raise ValueError("invalid worksheet prior_questions")
        for value in prior:
            _text(value, "prior question")
        public_rows[label_id] = row
    if set(origins) != set(public_rows):
        raise ValueError("private join map differs from worksheet labels")
    supplied = {}
    for row in labels:
        if not isinstance(row, Mapping) or not {"label_id", "gold_fact_ids"} <= set(row) <= {"label_id", "gold_fact_ids", "disputed"}:
            raise ValueError("invalid label fields")
        label_id = _text(row.get("label_id"), "label_id")
        if label_id in supplied:
            raise ValueError("duplicate supplied label_id")
        if label_id not in public_rows:
            raise ValueError("unknown supplied label_id")
        disputed = row.get("disputed", False)
        if type(disputed) is not bool:
            raise ValueError("disputed must be boolean")
        supplied[label_id] = {"gold_fact_ids": _facts(row.get("gold_fact_ids")), "disputed": disputed}
    if set(supplied) != set(public_rows):
        raise ValueError("missing labels; partial relabel imports are forbidden")
    joined = []
    seen_questions: set[str] = set()
    for label_id in sorted(public_rows):
        origin = origins[label_id]
        if not isinstance(origin, Mapping) or not {"question_id", "episode_id"} <= set(origin) <= set(_ORIGIN_KEYS):
            raise ValueError("invalid private origin")
        origin_copy = {key: _text(value, key) for key, value in origin.items()}
        if origin_copy["question_id"] in seen_questions:
            raise ValueError("duplicate question_id in private map")
        seen_questions.add(origin_copy["question_id"])
        joined.append({
            **origin_copy,
            "label_id": label_id,
            "role_id": public_rows[label_id]["role_id"],
            "question": public_rows[label_id]["question"],
            "logical_turn": public_rows[label_id]["logical_turn"],
            "gold_fact_ids": supplied[label_id]["gold_fact_ids"],
            "label_disputes": int(supplied[label_id]["disputed"]),
        })
    return joined
