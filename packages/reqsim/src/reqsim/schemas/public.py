"""Public-only interchange. This module cannot import evaluator or broker state."""

from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

Scalar: TypeAlias = StrictStr | StrictInt | StrictBool
Register: TypeAlias = dict[StrictStr, dict[StrictStr, Scalar]]
RoleId: TypeAlias = Literal["Operations", "Finance", "Support"]
Identifier: TypeAlias = Annotated[StrictStr, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,79}$")]
NonemptyText: TypeAlias = Annotated[StrictStr, Field(min_length=1, max_length=16000)]


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class CellRef(ClosedModel):
    requirement_id: Identifier
    clause: Identifier

    def key(self) -> tuple[str, str]:
        return self.requirement_id, self.clause


class Role(ClosedModel):
    role_id: RoleId
    responsibility: NonemptyText


class FieldDefinition(ClosedModel):
    ref: CellRef
    value_type: Literal["str", "int", "bool"]
    owner: RoleId
    lexicon: Annotated[list[NonemptyText], Field(min_length=1, max_length=16)]


class PublicBundle(ClosedModel):
    company_name: NonemptyText
    roles: Annotated[list[Role], Field(min_length=3, max_length=3)]
    fields: Annotated[list[FieldDefinition], Field(min_length=1, max_length=256)]
    policy: NonemptyText

    @model_validator(mode="after")
    def unique_fields_and_roles(self) -> "PublicBundle":
        if {role.role_id for role in self.roles} != {"Operations", "Finance", "Support"}:
            raise ValueError("exactly one of each public stakeholder role is required")
        refs = [field.ref.key() for field in self.fields]
        if len(set(refs)) != len(refs):
            raise ValueError("duplicate public field reference")
        return self

    def field_map(self) -> dict[tuple[str, str], FieldDefinition]:
        return {field.ref.key(): field for field in self.fields}

    def owner_map(self) -> dict[str, dict[str, str]]:
        result: dict[str, dict[str, str]] = {}
        for field in self.fields:
            result.setdefault(field.ref.requirement_id, {})[field.ref.clause] = field.owner
        return result

    def field_lexicon(self) -> dict[str, dict[str, list[str]]]:
        result: dict[str, dict[str, list[str]]] = {}
        for field in self.fields:
            result.setdefault(field.ref.requirement_id, {})[field.ref.clause] = list(field.lexicon)
        return result


class PublicScenario(ClosedModel):
    """On-disk public sample/dev projection; not the per-step agent observation."""

    scenario_id: Identifier
    ticket: NonemptyText
    register_before: Register
    public: PublicBundle


class RemainingCaps(ClosedModel):
    calls: Annotated[StrictInt, Field(ge=0, le=30)]
    asks: Annotated[StrictInt, Field(ge=0, le=8)]
    edits: Annotated[StrictInt, Field(ge=0, le=8)]


class PublicReply(ClosedModel):
    receipt_id: Identifier
    role_id: RoleId
    text: NonemptyText


class Observation(ClosedModel):
    """No scenario/family/cell labels, fact IDs, gold or private spec fields."""

    ticket: NonemptyText
    register: Register
    revisions: dict[StrictStr, dict[StrictStr, Annotated[StrictInt, Field(ge=0)]]]
    roles: list[Role]
    policy: NonemptyText
    fields: list[FieldDefinition]
    tool_schemas: dict[StrictStr, dict]
    replies: list[PublicReply]
    remaining: RemainingCaps


def public_json_schema() -> dict:
    """Generate at a later authorized runtime checkpoint, never at import time."""
    return PublicScenario.model_json_schema()
