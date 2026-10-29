"""Trusted dev-corpus admission diagnostics; execution is deferred in Dirty Mode."""
from __future__ import annotations

from collections import Counter
from typing import Any

from reqsim.schemas import CellRef, PublicScenario
from reqsim_eval.spec import GoldQuestion, Provenance, ScenarioSpec, public_projection

from .authoring import lint_matcher_questions, lint_scenario


def _forced_equalities(predicate: Any, target: tuple[str, str]) -> list[Any]:
    """Only mandatory conjunction/equality leaves prove this bounded witness form.

    An equality under any/implies is insufficient to prove incompatible choices.
    Other witness forms must receive an explicit verifier rather than label credit.
    """
    if predicate.op == "eq" and predicate.ref.key() == target:
        return [predicate.value]
    if predicate.op == "all":
        return [value for child in predicate.children for value in _forced_equalities(child, target)]
    return []


def lint_corpus(scenarios: list[ScenarioSpec], questions: list[Any], witnesses: list[Any],
                catalog: dict[str, Any], projections: dict[str, Any],
                exceptions: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    """Check actual dev sources, never trusting catalog counts or witness labels.

    Inputs are the complete dev scenario and projection directories. Witnesses use
    the authored necessity-witnesses.json shape, not a second schema export.
    """
    issues: list[dict[str, str]] = []

    def issue(code: str, detail: str) -> None:
        issues.append({"code": code, "detail": detail})

    ids = [spec.scenario_id for spec in scenarios]
    lookup = {spec.scenario_id: spec for spec in scenarios}
    families = Counter(spec.family_id for spec in scenarios)
    if len(ids) != len(set(ids)):
        issue("duplicate_scenario", "scenario identifiers must be unique")
    if len(scenarios) != 12:
        issue("dev_scenario_count", f"{len(scenarios)} != 12")
    if len(families) != 6 or any(count != 2 for count in families.values()):
        issue("dev_family_count", "require six distinct families with two scenarios each")
    declared = catalog.get("scenario_ids") if isinstance(catalog, dict) else None
    if (not isinstance(declared, list) or any(not isinstance(item, str) for item in declared)
            or len(declared) != len(set(declared)) or set(declared) != set(ids)):
        issue("catalog_scenarios", "catalog must enumerate each actual scenario exactly once")
    for key, actual in (("family_count", len(families)), ("question_count", len(questions)),
                        ("witness_count", len(witnesses))):
        if not isinstance(catalog, dict) or type(catalog.get(key)) is not int or catalog[key] != actual:
            issue("catalog_count", f"{key} must equal actual count {actual}")
    if set(projections) != set(ids):
        issue("projection_coverage", "one disk projection per scenario required")
    disk_public: dict[str, dict[str, Any]] = {}
    for spec in scenarios:
        raw = projections.get(spec.scenario_id)
        if raw is None:
            continue
        issues.extend({**item, "detail": f"{spec.scenario_id}: {item['detail']}"}
                      for item in lint_scenario(spec, raw, exceptions))
        try:
            public = PublicScenario.model_validate(raw).model_dump(mode="json")
        except (ValueError, TypeError):
            continue  # lint_scenario already reports the malformed projection.
        if public != public_projection(spec).model_dump(mode="json"):
            continue
        public.pop("scenario_id")
        disk_public[spec.scenario_id] = public
    issues.extend(lint_matcher_questions(questions, scenarios))
    reached: dict[str, set[str]] = {identity: set() for identity in ids}
    question_scenarios: set[str] = set()
    for raw in questions:
        try:
            question = GoldQuestion.model_validate(raw)
        except (ValueError, TypeError):
            continue
        if question.scenario_id in reached:
            question_scenarios.add(question.scenario_id)
            # Invalid history/gold must never count as binding-fact reachability.
            if not lint_matcher_questions([question], [lookup[question.scenario_id]], minimum=0):
                reached[question.scenario_id].update(question.gold_fact_ids)
    for spec in scenarios:
        if spec.scenario_id not in question_scenarios:
            issue("missing_scenario_questions", spec.scenario_id)
        for constraint in spec.constraints:
            if constraint.binding:
                for fact_id in constraint.fact_ids:
                    if fact_id not in reached[spec.scenario_id]:
                        issue("unreachable_binding_fact", f"{spec.scenario_id}:{fact_id}")

    witness_ids: set[str] = set()
    covered: set[str] = set()
    required = {"witness_id", "family_id", "scenario_ids", "target", "required_values",
                "public_input_fields", "reason", "verification", "provenance"}
    # Lazy trusted evaluator import; authored states remain independent inputs.
    from reqsim_eval.reqgrade import grade
    for index, witness in enumerate(witnesses):
        if not isinstance(witness, dict) or set(witness) != required:
            issue("invalid_witness", f"{index}: unexpected or missing fields")
            continue
        label = witness["witness_id"]
        pair = witness["scenario_ids"]
        values = witness["required_values"]
        if (not isinstance(label, str) or not label or label in witness_ids
                or not isinstance(witness["family_id"], str)
                or not isinstance(pair, list) or len(pair) != 2
                or any(not isinstance(item, str) for item in pair) or pair[0] == pair[1]
                or any(item not in lookup for item in pair)
                or not isinstance(values, list) or len(values) != 2
                or any(type(value) not in (str, int, bool) for value in values)
                or any(not isinstance(witness[key], str) or not witness[key].strip()
                       for key in ("reason", "verification"))):
            issue("invalid_witness", f"{index}: invalid identity, pair, values or rationale")
            continue
        witness_ids.add(label)
        try:
            target = CellRef.model_validate(witness["target"]).key()
            Provenance.model_validate(witness["provenance"])
        except (ValueError, TypeError) as exc:
            issue("invalid_witness", f"{label}: {exc}")
            continue
        left, right = (lookup[identity] for identity in pair)
        if (left.family_id != witness["family_id"] or right.family_id != witness["family_id"]
                or set(pair) != {spec.scenario_id for spec in scenarios if spec.family_id == left.family_id}):
            issue("witness_family", label)
            continue
        if witness["public_input_fields"] != ["hidden_ticket", "register_before", "public"]:
            issue("witness_input_declaration", label)
            continue
        if (pair[0] not in disk_public or pair[1] not in disk_public
                or disk_public[pair[0]] != disk_public[pair[1]]):
            issue("witness_public_mismatch", label)
            continue
        if type(values[0]) is type(values[1]) and values[0] == values[1]:
            issue("witness_compatible_values", label)
            continue
        proven = True
        for spec, value in zip((left, right), values):
            forced = [candidate for constraint in spec.constraints if constraint.binding
                      for candidate in _forced_equalities(constraint.predicate, target)]
            if not forced or any(type(candidate) is not type(value) or candidate != value for candidate in forced):
                issue("witness_target_predicate", f"{label}:{spec.scenario_id}")
                proven = False
                continue
            # A contradictory/unsatisfiable spec cannot establish necessity. Require
            # an independently authored source state satisfying the full specification
            # with the declared target value, not an expected-valid label alone.
            states = [vector.final_register for vector in spec.truth_vectors]
            if not any(type(state.get(target[0], {}).get(target[1])) is type(value)
                       and state.get(target[0], {}).get(target[1]) == value
                       and grade(spec.register_before, state, spec)["state_satisfied"] for state in states):
                issue("witness_missing_valid_state", f"{label}:{spec.scenario_id}")
                proven = False
        if proven:
            if left.family_id in covered:
                issue("duplicate_family_witness", label)
            covered.add(left.family_id)
    if covered != set(families):
        issue("witness_family_coverage", "each dev family requires a valid necessity pair")
    return issues
