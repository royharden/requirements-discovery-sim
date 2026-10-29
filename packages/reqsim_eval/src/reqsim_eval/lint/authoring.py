"""Authoring diagnostics; running them is deferred during construction."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from reqsim_eval.spec import ScenarioSpec, public_projection


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _scalars(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _scalars(item)
    elif isinstance(value, list):
        for item in value:
            yield from _scalars(item)
    else:
        yield value


def _literals(node: dict[str, Any]) -> Iterable[Any]:
    if "value" in node:
        yield node["value"]
    yield from node.get("values", [])
    for child in node.get("children", []):
        yield from _literals(child)
    for branch in ("antecedent", "consequent"):
        if node.get(branch) is not None:
            yield from _literals(node[branch])


def lint_scenario(spec: ScenarioSpec, projection: dict[str, Any] | None = None,
                  exceptions: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    def issue(code: str, detail: str) -> None:
        issues.append({"code": code, "detail": detail})

    facts = {fact.fact_id: fact for fact in spec.facts}
    role_ids = {role.role_id for role in spec.public.roles}
    for fact in spec.facts:
        if fact.role_id not in role_ids:
            issue("unknown_owner", fact.fact_id)
        if len(set(fact.trigger_examples)) < 3:
            issue("trigger_coverage", fact.fact_id)
        if not fact.topic_tags:
            issue("missing_topics", fact.fact_id)
        if fact.reveal_rule.requires_fact_id and fact.reveal_rule.requires_fact_id not in facts:
            issue("missing_followup_fact", fact.fact_id)
    for constraint in spec.constraints:
        if constraint.binding and not constraint.fact_ids:
            issue("unreachable_constraint", constraint.constraint_id)
        for fact_id in constraint.fact_ids:
            if fact_id not in facts:
                issue("unreachable_constraint", f"{constraint.constraint_id}:{fact_id}")
            elif facts[fact_id].reveal_rule.kind == "distractor" and constraint.binding:
                issue("distractor_binding", f"{constraint.constraint_id}:{fact_id}")
    # A requires-fact cycle cannot be satisfied from an empty episode.
    for start in facts:
        seen: set[str] = set()
        current: str | None = start
        while current in facts:
            if current in seen:
                issue("disclosure_cycle", start)
                break
            seen.add(current)
            current = facts[current].reveal_rule.requires_fact_id
    valid = sum(all(vector.expected_goals.values()) and all(vector.expected_constraints.values())
                and not vector.expected_wrong_changes for vector in spec.truth_vectors)
    if valid < 2 or len(spec.truth_vectors) - valid < 2:
        issue("truth_vector_coverage", "at least two valid and two invalid states required")

    public = public_projection(spec).model_dump(mode="json") if projection is None else dict(projection)
    # PublicScenario is a trusted on-disk interchange, not an Observation. Its
    # identifier must be removed before any agent exposure and is allowed only here.
    if public.get("scenario_id") == spec.scenario_id:
        public.pop("scenario_id")
    public_strings = list(_strings(public))
    public_scalars = list(_scalars(public))
    public_text = "\n".join(public_strings)
    private_ids = [fact.fact_id for fact in spec.facts] + [c.constraint_id for c in spec.constraints]
    private_ids += [spec.scenario_id, spec.family_id]
    for identifier in private_ids:
        if re.search(r"(?<!\w)" + re.escape(identifier) + r"(?!\w)", public_text):
            issue("private_id_leak", identifier)
    for fact in spec.facts:
        for span in (fact.text, fact.full_text, *fact.trigger_examples):
            if span and span.casefold() in public_text.casefold():
                issue("answer_span_leak", fact.fact_id)
    for text in public_strings:
        if "REQSIM_PRIVATE_CANARY" in text:
            issue("canary_leak", "private canary present")
    approved = []
    for entry in exceptions or []:
        if set(entry) != {"scenario_id", "value", "reason"} or not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            issue("invalid_exception", json.dumps(entry, sort_keys=True))
        elif entry["scenario_id"] == spec.scenario_id:
            approved.append(entry["value"])
    for constraint in spec.constraints:
        if not constraint.binding:
            continue
        for literal in _literals(constraint.predicate.model_dump(exclude_none=True)):
            if any(type(literal) is type(item) and literal == item for item in approved):
                continue
            exact = any(type(literal) is type(item) and literal == item for item in public_scalars)
            embedded = isinstance(literal, str) and len(literal) >= 3 and literal.casefold() in public_text.casefold()
            if exact or embedded:
                issue("hidden_value_leak", constraint.constraint_id)
    return issues


def lint_matcher_questions(questions: list[Any], scenarios: list[ScenarioSpec], *, minimum: int = 120) -> list[dict[str, str]]:
    issues = []
    lookup = {spec.scenario_id: spec for spec in scenarios}
    if len(questions) < minimum:
        issues.append({"code": "matcher_count", "detail": f"{len(questions)} < {minimum}"})
    seen = set()
    for question in questions:
        identity = question.question_id
        if identity in seen:
            issues.append({"code": "duplicate_question", "detail": identity})
        seen.add(identity)
        spec = lookup.get(question.scenario_id)
        if spec is None:
            issues.append({"code": "unknown_scenario", "detail": identity})
            continue
        facts = {fact.fact_id: fact for fact in spec.facts}
        for fact_id in question.gold_fact_ids:
            fact = facts.get(fact_id)
            if fact is None or fact.role_id != question.role_id:
                issues.append({"code": "gold_owner", "detail": identity})
        if any(question.text in fact.trigger_examples for fact in spec.facts):
            issues.append({"code": "question_is_trigger", "detail": identity})
    return issues
