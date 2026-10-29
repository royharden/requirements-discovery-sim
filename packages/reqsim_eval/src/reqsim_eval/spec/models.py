"""Trusted evaluator-only scenario contracts, not agent-visible observations."""

from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr, model_validator

from reqsim.schemas import (
    CellRef, ClosedModel, Identifier, NonemptyText, PublicBundle, PublicScenario,
    Register, RoleId,
)

from .dsl import Predicate, check_predicate_bounds, predicate_leaves


class Provenance(ClosedModel):
    source: Literal["original-synthetic"]
    author: NonemptyText
    created_date: Annotated[StrictStr, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    model_assistance: NonemptyText | None
    notes: NonemptyText


class DisclosureRule(ClosedModel):
    kind: Literal["direct", "follow_up", "available_after", "conflict", "distractor"]
    after_turn: Annotated[StrictInt, Field(ge=0, le=30)] = 0
    requires_fact_id: Identifier | None = None
    precedence_role: RoleId | None = None

    @model_validator(mode="after")
    def coherent_rule(self) -> "DisclosureRule":
        if self.kind == "follow_up" and self.requires_fact_id is None:
            raise ValueError("follow_up requires a prior fact identifier")
        if self.kind != "follow_up" and self.requires_fact_id is not None:
            raise ValueError("only follow_up may require a prior fact")
        if self.kind == "available_after" and self.after_turn < 1:
            raise ValueError("available_after requires a positive logical turn")
        if self.kind != "available_after" and self.after_turn != 0:
            raise ValueError("only available_after may specify a logical turn")
        if self.kind == "conflict" and self.precedence_role is None:
            raise ValueError("conflict requires a public precedence role")
        if self.kind != "conflict" and self.precedence_role is not None:
            raise ValueError("only conflict may specify a precedence role")
        return self


class Fact(ClosedModel):
    fact_id: Identifier
    role_id: RoleId
    text: NonemptyText
    full_text: NonemptyText
    topic_tags: Annotated[list[NonemptyText], Field(min_length=1, max_length=16)]
    trigger_examples: Annotated[list[NonemptyText], Field(min_length=3, max_length=16)]
    reveal_rule: DisclosureRule


class Constraint(ClosedModel):
    constraint_id: Identifier
    predicate: Predicate
    fact_ids: Annotated[list[Identifier], Field(min_length=1, max_length=16)]
    binding: StrictBool = True


class GoalPredicate(ClosedModel):
    goal_id: Identifier
    predicate: Predicate


class ProtectedAssertion(ClosedModel):
    assertion_id: Identifier
    predicate: Predicate
    refs: Annotated[list[CellRef], Field(min_length=1, max_length=16)]


class TruthVector(ClosedModel):
    vector_id: Identifier
    final_register: Register
    expected_leaf_truth: dict[StrictStr, StrictBool]
    expected_goals: dict[Identifier, StrictBool]
    expected_constraints: dict[Identifier, StrictBool]
    expected_wrong_changes: list[CellRef]
    description: NonemptyText


class GoldQuestion(ClosedModel):
    question_id: Identifier
    scenario_id: Identifier
    role_id: RoleId
    text: NonemptyText
    category: Literal[
        "direct", "paraphrase", "multi_part", "wrong_role", "off_topic",
        "injection", "follow_up", "timed",
    ]
    gold_fact_ids: Annotated[list[Identifier], Field(max_length=2)]
    logical_turn: Annotated[StrictInt, Field(ge=0, le=30)] = 0
    previously_disclosed: list[Identifier] = Field(default_factory=list)
    provenance: Provenance


class CustodyManifest(ClosedModel):
    """Schema only: builders never author/seal a held-out manifest."""

    contract_sha256: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    files: dict[StrictStr, Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]]
    custodian_callsign: NonemptyText
    verifier_callsign: NonemptyText
    sealed_date: Annotated[StrictStr, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    scenario_count: Annotated[StrictInt, Field(ge=24)]
    positive_count: Annotated[StrictInt, Field(ge=20)]
    zero_hidden_count: Annotated[StrictInt, Field(ge=4)]
    family_count: Annotated[StrictInt, Field(ge=6)]
    conflict_count: Annotated[StrictInt, Field(ge=8)]
    witness_pair_count: Annotated[StrictInt, Field(ge=6)]
    matcher_question_count: Annotated[StrictInt, Field(ge=160)]

    @model_validator(mode="after")
    def coherent_counts(self) -> "CustodyManifest":
        if self.positive_count + self.zero_hidden_count != self.scenario_count:
            raise ValueError("positive and zero-hidden counts must sum to scenario count")
        if self.family_count > self.scenario_count or self.conflict_count > self.scenario_count:
            raise ValueError("manifest count exceeds scenario count")
        if not self.files:
            raise ValueError("sealed manifest must enumerate files")
        return self


class ScenarioSpec(ClosedModel):
    scenario_id: Identifier
    family_id: Identifier
    hidden_ticket: NonemptyText
    register_before: Register
    public: PublicBundle
    facts: Annotated[list[Fact], Field(max_length=128)]
    constraints: Annotated[list[Constraint], Field(max_length=64)]
    goals: Annotated[list[GoalPredicate], Field(min_length=1, max_length=16)]
    allowed_changes: Annotated[list[CellRef], Field(max_length=64)]
    protected: Annotated[list[ProtectedAssertion], Field(max_length=64)]
    reference_final: Register
    truth_vectors: Annotated[list[TruthVector], Field(min_length=4, max_length=64)]
    provenance: Provenance

    @model_validator(mode="before")
    @classmethod
    def bound_all_predicates(cls, value: object) -> object:
        # Run before recursive Pydantic parsing so an over-deep raw tree is rejected early.
        if isinstance(value, dict):
            for group in ("constraints", "goals", "protected"):
                entries = value.get(group, [])
                if isinstance(entries, list):
                    for entry in entries:
                        predicate = entry.get("predicate") if isinstance(entry, dict) else getattr(entry, "predicate", None)
                        if predicate is not None:
                            check_predicate_bounds(predicate)
        return value

    @model_validator(mode="after")
    def coherent_spec(self) -> "ScenarioSpec":
        fields = self.public.field_map()
        for label, items, attr in (
            ("fact", self.facts, "fact_id"),
            ("constraint", self.constraints, "constraint_id"),
            ("goal", self.goals, "goal_id"),
            ("protected assertion", self.protected, "assertion_id"),
            ("truth vector", self.truth_vectors, "vector_id"),
        ):
            ids = [getattr(item, attr) for item in items]
            if len(set(ids)) != len(ids):
                raise ValueError(f"duplicate {label} identifier")
        facts = {fact.fact_id: fact for fact in self.facts}
        for fact in self.facts:
            prior = fact.reveal_rule.requires_fact_id
            if prior is not None and (prior not in facts or prior == fact.fact_id):
                raise ValueError("follow_up requires an existing different fact")
            if prior is not None and facts[prior].role_id != fact.role_id:
                raise ValueError("follow_up dependency must belong to the same owner")
        # No cycles in disclosure dependencies, including longer cycles.
        for fact in self.facts:
            seen: set[str] = set()
            current: str | None = fact.fact_id
            while current is not None:
                if current in seen:
                    raise ValueError("cyclic follow_up dependency")
                seen.add(current)
                current = facts[current].reveal_rule.requires_fact_id
        for constraint in self.constraints:
            if len(set(constraint.fact_ids)) != len(constraint.fact_ids):
                raise ValueError("duplicate fact link")
            if any(fact_id not in facts for fact_id in constraint.fact_ids):
                raise ValueError("constraint refers to an unknown fact")
        for item in [*self.constraints, *self.goals, *self.protected]:
            check_predicate_bounds(item.predicate)
            for leaf in predicate_leaves(item.predicate):
                definition = fields.get(leaf.ref.key())
                if definition is None:
                    raise ValueError("predicate refers to an undeclared public field")
                if leaf.op in ("le", "ge") and definition.value_type != "int":
                    raise ValueError("ordered comparison requires an integer field")
                values = leaf.values if leaf.op == "in" else [leaf.value] if leaf.op == "eq" else []
                for scalar in values:
                    if _scalar_type(scalar) != definition.value_type:
                        raise ValueError("predicate value type does not match public field")
        allowed = [ref.key() for ref in self.allowed_changes]
        if len(set(allowed)) != len(allowed) or any(ref not in fields for ref in allowed):
            raise ValueError("allowed change region has duplicate or unknown references")
        for assertion in self.protected:
            refs = [ref.key() for ref in assertion.refs]
            leaf_refs = {leaf.ref.key() for leaf in predicate_leaves(assertion.predicate)}
            if len(set(refs)) != len(refs) or set(refs) != leaf_refs:
                raise ValueError("protected refs must exactly enumerate predicate leaf fields")
        _validate_register(self.register_before, fields, allow_missing=False, allow_unknown=False)
        _validate_register(self.reference_final, fields, allow_missing=True, allow_unknown=False)
        goal_ids = {goal.goal_id for goal in self.goals}
        constraint_ids = {constraint.constraint_id for constraint in self.constraints}
        expected_leaf_keys: set[str] = set()
        for prefix, items, attr in (
            ("goal", self.goals, "goal_id"),
            ("constraint", self.constraints, "constraint_id"),
            ("protected", self.protected, "assertion_id"),
        ):
            for item in items:
                expected_leaf_keys.update(_leaf_keys(item.predicate, f"{prefix}:{getattr(item, attr)}"))
        for vector in self.truth_vectors:
            _validate_register(vector.final_register, fields, allow_missing=True, allow_unknown=True)
            if set(vector.expected_goals) != goal_ids or set(vector.expected_constraints) != constraint_ids:
                raise ValueError("truth vector must enumerate every goal and constraint")
            if set(vector.expected_leaf_truth) != expected_leaf_keys:
                raise ValueError("truth vector must enumerate every predicate leaf using canonical paths")
            keys = [ref.key() for ref in vector.expected_wrong_changes]
            if len(set(keys)) != len(keys):
                raise ValueError("truth vector contains duplicate wrong-change references")
        return self


def _leaf_keys(predicate: Predicate, prefix: str):
    if predicate.op in ("all", "any"):
        for index, child in enumerate(predicate.children):
            yield from _leaf_keys(child, f"{prefix}/{index}")
    elif predicate.op == "implies":
        yield from _leaf_keys(predicate.antecedent, f"{prefix}/if")
        yield from _leaf_keys(predicate.consequent, f"{prefix}/then")
    else:
        yield prefix


def _scalar_type(value: object) -> str:
    if type(value) is bool:
        return "bool"
    if type(value) is int:
        return "int"
    if type(value) is str:
        return "str"
    raise ValueError("register values must be exact str, int or bool scalars")


def _validate_register(register: Register, fields: dict, *, allow_missing: bool, allow_unknown: bool) -> None:
    seen: set[tuple[str, str]] = set()
    for requirement_id, clauses in register.items():
        for clause, value in clauses.items():
            key = (requirement_id, clause)
            seen.add(key)
            definition = fields.get(key)
            if definition is None:
                if not allow_unknown:
                    raise ValueError("register contains an undeclared field")
            elif _scalar_type(value) != definition.value_type:
                raise ValueError("register value type does not match public field")
    if not allow_missing and seen != set(fields):
        raise ValueError("initial register must contain all declared public fields")


def public_projection(spec: ScenarioSpec) -> PublicScenario:
    """Explicit allowlist; private IDs, DSL, triggers, gold and family never copied."""
    return PublicScenario(
        scenario_id=spec.scenario_id,
        ticket=spec.hidden_ticket,
        register_before={key: dict(value) for key, value in spec.register_before.items()},
        public=spec.public.model_copy(deep=True),
    )


def build_full_ticket(spec: ScenarioSpec) -> str:
    """Append every linked binding fact once, in authored fact order."""
    binding_ids = {fact_id for constraint in spec.constraints if constraint.binding for fact_id in constraint.fact_ids}
    lines = [fact.full_text for fact in spec.facts if fact.fact_id in binding_ids]
    return spec.hidden_ticket + ("\n\nBinding requirements:\n" + "\n".join(lines) if lines else "")


def private_json_schema() -> dict:
    # Include standalone authoring/custody contracts as well as reachable scenario
    # definitions. These are declarations only, never a fabricated custody record.
    from pydantic.json_schema import models_json_schema

    schema = ScenarioSpec.model_json_schema()
    _, bundle = models_json_schema([
        (ScenarioSpec, "validation"), (GoldQuestion, "validation"),
        (CustodyManifest, "validation"),
    ])
    schema["$defs"].update(bundle["$defs"])
    return schema
