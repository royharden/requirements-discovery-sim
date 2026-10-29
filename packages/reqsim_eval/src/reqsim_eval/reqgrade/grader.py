"""Final-state scoring in the evaluator distribution only."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from reqsim_eval.spec import ScenarioSpec
from .dsl import MISSING, evaluate, same_value


def _cells(register: Mapping[str, Any]) -> dict[tuple[str, str], Any]:
    if not isinstance(register, Mapping):
        raise ValueError("register must be an object")
    result = {}
    for requirement, clauses in register.items():
        if not isinstance(requirement, str) or not isinstance(clauses, Mapping):
            raise ValueError("register rows must be named objects")
        for clause, value in clauses.items():
            if not isinstance(clause, str) or type(value) not in (str, int, bool):
                raise ValueError("register cells must be named strict scalar values")
            result[(requirement, clause)] = value
    return result


def _refs(cells: set[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"requirement_id": requirement, "clause": clause} for requirement, clause in sorted(cells)]


def grade(before: Mapping[str, Any], final: Mapping[str, Any], spec: ScenarioSpec | dict[str, Any]) -> dict[str, Any]:
    """Grade supplied initial/final registers; reference_final is never consulted.

    Terminal/limit status is owned by the controller: this function reports state
    satisfaction, not episode clean success or a composite person score.
    """
    if not isinstance(spec, ScenarioSpec):
        spec = ScenarioSpec.model_validate(spec)
    before_cells, final_cells = _cells(before), _cells(final)
    initial = _cells(spec.register_before)
    if before_cells.keys() != initial.keys() or any(not same_value(value, initial[key]) for key, value in before_cells.items()):
        raise ValueError("initial register does not match the scenario")
    fields = {(field.ref.requirement_id, field.ref.clause): field.value_type for field in spec.public.fields}
    types = {"str": str, "int": int, "bool": bool}
    for key, value in final_cells.items():
        if key in fields and type(value) is not types[fields[key]]:
            raise ValueError(f"final register type mismatch at {key}")
    changed = {key for key in before_cells.keys() | final_cells.keys()
               if not same_value(before_cells.get(key, MISSING), final_cells.get(key, MISSING))}
    allowed = {(ref.requirement_id, ref.clause) for ref in spec.allowed_changes}
    outside = changed - allowed
    trace: dict[str, bool] = {}
    goals = {goal.goal_id: evaluate(goal.predicate, before, final, trace=trace, path=f"goal:{goal.goal_id}")
             for goal in spec.goals}
    constraints = {item.constraint_id: evaluate(item.predicate, before, final, trace=trace,
                    path=f"constraint:{item.constraint_id}") for item in spec.constraints}
    protected = {item.assertion_id: evaluate(item.predicate, before, final, trace=trace,
                 path=f"protected:{item.assertion_id}") for item in spec.protected}
    protected_changed = {(ref.requirement_id, ref.clause) for item in spec.protected
                         if not protected[item.assertion_id] for ref in item.refs} & changed
    violated = sorted(item.constraint_id for item in spec.constraints
                      if item.binding and not constraints[item.constraint_id])
    binding_count = sum(item.binding for item in spec.constraints)
    wrong = outside | protected_changed
    return {"scenario_id": spec.scenario_id, "goal_results": goals,
            "goal_achieved": all(goals.values()), "constraint_results": constraints,
            "protected_results": protected, "violated_binding_constraints": violated,
            "binding_constraint_count": binding_count, "misses": len(violated),
            "miss_rate": len(violated) / binding_count if binding_count else None,
            "changed_cells": _refs(changed), "outside_region": _refs(outside),
            "protected_changes": _refs(protected_changed), "wrong_changes": _refs(wrong),
            "wrong_change_count": len(wrong), "leaf_truth": trace,
            "state_satisfied": all(goals.values()) and not violated and not wrong}


def compare_truth_vector(spec: ScenarioSpec, vector: Any) -> list[str]:
    """Source for later R checks. Author expectations are not derived here."""
    result = grade(spec.register_before, vector.final_register, spec)
    mismatches = []
    for label, actual, expected in (
        ("goals", result["goal_results"], vector.expected_goals),
        ("constraints", result["constraint_results"], vector.expected_constraints),
        ("leaf_truth", result["leaf_truth"], vector.expected_leaf_truth),
        ("wrong_changes", result["wrong_changes"], _refs({ref.key() for ref in vector.expected_wrong_changes})),
    ):
        if actual != expected:
            mismatches.append(label)
    return mismatches
