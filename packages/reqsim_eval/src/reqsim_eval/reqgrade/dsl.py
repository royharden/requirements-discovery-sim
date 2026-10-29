"""Closed state predicates. No expressions, code evaluation or reference solution."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from reqsim_eval.spec import parse_predicate

MISSING = object()


def cell_value(register: Mapping[str, Any], ref: Mapping[str, str]) -> Any:
    return register.get(ref["requirement_id"], {}).get(ref["clause"], MISSING)


def same_value(left: Any, right: Any) -> bool:
    """Type identity prevents Python's True == 1 from changing a verdict."""
    return type(left) is type(right) and left == right


def evaluate(predicate: Any, before: Mapping[str, Any], final: Mapping[str, Any],
             *, trace: dict[str, bool] | None = None, path: str = "root") -> bool:
    parsed = parse_predicate(predicate.model_dump() if hasattr(predicate, "model_dump") else predicate)
    node = parsed.model_dump(exclude_none=True)
    return _evaluate(node, before, final, trace, path)


def _evaluate(node: dict[str, Any], before: Mapping[str, Any], final: Mapping[str, Any],
              trace: dict[str, bool] | None, path: str) -> bool:
    op = node["op"]
    if op in ("all", "any"):
        values = [_evaluate(child, before, final, trace, f"{path}/{index}")
                  for index, child in enumerate(node["children"])]
        return all(values) if op == "all" else any(values)
    if op == "implies":
        premise = _evaluate(node["antecedent"], before, final, trace, path + "/if")
        conclusion = _evaluate(node["consequent"], before, final, trace, path + "/then")
        return not premise or conclusion
    current = cell_value(final, node["ref"])
    previous = cell_value(before, node["ref"])
    if op == "exists":
        result = current is not MISSING
    elif op == "unchanged":
        result = same_value(previous, current)
    elif current is MISSING:
        result = False
    elif op == "eq":
        result = same_value(current, node["value"])
    elif op == "in":
        result = any(same_value(current, option) for option in node["values"])
    elif op in ("le", "ge"):
        if type(current) is not int or type(node["value"]) is not int:
            raise ValueError("ordered predicates require integers, never booleans")
        result = current <= node["value"] if op == "le" else current >= node["value"]
    else:
        raise ValueError(f"unknown predicate operator: {op}")
    if trace is not None:
        trace[path] = result
    return result
