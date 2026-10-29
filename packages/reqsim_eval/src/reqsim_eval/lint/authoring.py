"""Authoring diagnostics; running them is deferred during construction."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from reqsim.schemas import PublicScenario
from reqsim_eval.spec import GoldQuestion, ScenarioSpec, public_projection


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _scalars(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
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
    # Imported only when the trusted lint is invoked; never derive expectations.
    from reqsim_eval.reqgrade import compare_truth_vector, grade
    valid = 0
    for vector in spec.truth_vectors:
        mismatches = compare_truth_vector(spec, vector)
        if mismatches:
            issue("truth_vector_mismatch", f"{vector.vector_id}: {','.join(mismatches)}")
        result = grade(spec.register_before, vector.final_register, spec)
        valid += int(result["state_satisfied"])
    if valid < 2 or len(spec.truth_vectors) - valid < 2:
        issue("truth_vector_coverage", "at least two valid and two invalid states required")
    if not grade(spec.register_before, spec.reference_final, spec)["state_satisfied"]:
        issue("reference_unsatisfied", spec.scenario_id)

    try:
        public = (public_projection(spec) if projection is None else
                  PublicScenario.model_validate(projection)).model_dump(mode="json")
    except (ValueError, TypeError) as exc:
        issue("invalid_projection", str(exc))
        # Inspect malformed inputs too, so bad shape cannot conceal key/value leaks.
        public = dict(projection) if isinstance(projection, dict) else {}
    if projection is not None and public != public_projection(spec).model_dump(mode="json"):
        issue("projection_mismatch", spec.scenario_id)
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
        if (not isinstance(entry, dict) or set(entry) != {"scenario_id", "value", "reason"}
                or not isinstance(entry.get("scenario_id"), str)
                or type(entry.get("value")) not in (str, int, bool)
                or not isinstance(entry.get("reason"), str) or not entry["reason"].strip()):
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
            if type(literal) is int:
                embedded = re.search(r"(?<![\w.])" + re.escape(str(literal)) + r"(?![\w.])", public_text) is not None
            if exact or embedded:
                issue("hidden_value_leak", constraint.constraint_id)
    return issues


def lint_matcher_questions(questions: list[Any], scenarios: list[ScenarioSpec], *, minimum: int = 120) -> list[dict[str, str]]:
    issues = []
    lookup = {spec.scenario_id: spec for spec in scenarios}
    if len(questions) < minimum:
        issues.append({"code": "matcher_count", "detail": f"{len(questions)} < {minimum}"})
    seen = set()
    for index, raw in enumerate(questions):
        try:
            question = GoldQuestion.model_validate(raw)
        except (ValueError, TypeError) as exc:
            issues.append({"code": "invalid_question", "detail": f"{index}: {exc}"})
            continue
        identity = question.question_id
        if identity in seen:
            issues.append({"code": "duplicate_question", "detail": identity})
        seen.add(identity)
        spec = lookup.get(question.scenario_id)
        if spec is None:
            issues.append({"code": "unknown_scenario", "detail": identity})
            continue
        facts = {fact.fact_id: fact for fact in spec.facts}
        prior = question.previously_disclosed
        if len(set(prior)) != len(prior):
            issues.append({"code": "duplicate_prior_fact", "detail": identity})
        if len(prior) > 2 * question.logical_turn:
            issues.append({"code": "impossible_history", "detail": identity})
        # This is an ordered disclosure history, all strictly before this ask.
        # A follow-up predecessor must occur earlier, never be invented in this ask.
        disclosed: set[str] = set()
        for fact_id in prior:
            fact = facts.get(fact_id)
            if fact is None:
                issues.append({"code": "unknown_prior_fact", "detail": f"{identity}:{fact_id}"})
                continue
            rule = fact.reveal_rule
            if (rule.kind == "available_after" and rule.after_turn >= question.logical_turn
                    or rule.kind == "follow_up" and rule.requires_fact_id not in disclosed):
                issues.append({"code": "ineligible_prior_fact", "detail": f"{identity}:{fact_id}"})
            disclosed.add(fact_id)
        if len(set(question.gold_fact_ids)) != len(question.gold_fact_ids):
            issues.append({"code": "duplicate_gold_fact", "detail": identity})
        if question.category in ("wrong_role", "off_topic") and question.gold_fact_ids:
            issues.append({"code": "negative_question_gold", "detail": identity})
        for fact_id in question.gold_fact_ids:
            fact = facts.get(fact_id)
            if fact is None or fact.role_id != question.role_id:
                issues.append({"code": "gold_owner", "detail": identity})
                continue
            rule = fact.reveal_rule
            if (rule.kind == "available_after" and question.logical_turn < rule.after_turn
                    or rule.kind == "follow_up" and rule.requires_fact_id not in disclosed):
                issues.append({"code": "ineligible_gold_fact", "detail": f"{identity}:{fact_id}"})
        if any(question.text in fact.trigger_examples for fact in spec.facts):
            issues.append({"code": "question_is_trigger", "detail": identity})
    return issues
