"""JSON adapter and lazy CLI dispatch entry for evaluator metrics.

Input object: {"slots": [ScheduledSlot field mappings], "grades": [GradeRow
field mappings]}. This is a provisional interchange, not D1's contract-v1.
Only final-state grader exports and schedule metadata belong here; never raw
private scenario text or reference solutions. Missing grades are permitted and
reported as incomplete; extra/duplicate rows or malformed fields are rejected.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Mapping

from reqsim_eval.metrics import GradeRow, ScheduledSlot, paired_comparison, summarize


def aggregate(document: Mapping[str, object], *, bootstrap_seed: int = 2201) -> dict[str, object]:
    if set(document) != {"slots", "grades"}:
        raise ValueError("expected exactly slots and grades")
    if not isinstance(document["slots"], list) or not isinstance(document["grades"], list):
        raise ValueError("slots and grades must be lists")
    slots = [ScheduledSlot(**value) for value in document["slots"]]
    grades = [GradeRow(**value) for value in document["grades"]]
    agents = sorted({slot.agent_id for slot in slots})
    comparisons = [
        paired_comparison(slots, grades, agent_id=agent, left_cell=left, right_cell=right, seed=bootstrap_seed)
        for agent in agents
        for left, right in (
            ("ACCESS_FREE", "HIDDEN_NOACCESS"),
            ("ACCESS_GATED", "ACCESS_FREE"),
            ("HIDDEN_NOACCESS", "FULL"),
        )
    ]
    return {
        "schema": "reqsim-metrics-provisional-v1",
        "outcomes": summarize(slots, grades, bootstrap_seed=bootstrap_seed),
        "comparisons": comparisons,
        "interpretation": "descriptive_only; no study or admission acceptance implied",
    }


def metrics_main(argv: list[str] | None = None) -> int:
    """D1 CLI may lazily dispatch `metrics` here after integration."""
    parser = argparse.ArgumentParser(description="Aggregate explicit planned slots and grader exports")
    parser.add_argument("input", type=Path)
    parser.add_argument("--bootstrap-seed", type=int, default=2201)
    args = parser.parse_args(argv)
    document = json.loads(args.input.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("metrics input must be an object")
    print(json.dumps(aggregate(document, bootstrap_seed=args.bootstrap_seed), sort_keys=True, allow_nan=False))
    return 0
