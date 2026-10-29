"""Matcher instrument evaluation; no dataset is opened or executed on import.

``evaluate_questions(rows)`` accepts explicit gold/selected fact-id lists and returns
Table B raw counts, denominators and per-category rates. It performs no matching.
The supplied rows must be authorized evaluator exports, never agent observations.
"""

from .metrics import FLOOR_LIMITS, evaluate_questions

__all__ = ["FLOOR_LIMITS", "evaluate_questions"]
