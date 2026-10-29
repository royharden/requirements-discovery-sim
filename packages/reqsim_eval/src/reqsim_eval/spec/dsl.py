"""Closed declarative grammar. No eval, expressions, paths or executable strings."""

from typing import Annotated, Literal, TypeAlias, Union

from pydantic import Field, StrictInt, TypeAdapter

from reqsim.schemas import CellRef, ClosedModel, Scalar


class EqPredicate(ClosedModel):
    op: Literal["eq"]
    ref: CellRef
    value: Scalar


class InPredicate(ClosedModel):
    op: Literal["in"]
    ref: CellRef
    values: Annotated[list[Scalar], Field(min_length=1, max_length=16)]


class LePredicate(ClosedModel):
    op: Literal["le"]
    ref: CellRef
    value: StrictInt


class GePredicate(ClosedModel):
    op: Literal["ge"]
    ref: CellRef
    value: StrictInt


class ExistsPredicate(ClosedModel):
    op: Literal["exists"]
    ref: CellRef


class UnchangedPredicate(ClosedModel):
    op: Literal["unchanged"]
    ref: CellRef


class AllPredicate(ClosedModel):
    op: Literal["all"]
    children: Annotated[list["Predicate"], Field(min_length=1, max_length=16)]


class AnyPredicate(ClosedModel):
    op: Literal["any"]
    children: Annotated[list["Predicate"], Field(min_length=1, max_length=16)]


class ImpliesPredicate(ClosedModel):
    op: Literal["implies"]
    antecedent: "Predicate"
    consequent: "Predicate"


Predicate: TypeAlias = Annotated[
    Union[EqPredicate, InPredicate, LePredicate, GePredicate, ExistsPredicate,
          UnchangedPredicate, AllPredicate, AnyPredicate, ImpliesPredicate],
    Field(discriminator="op"),
]

for _recursive_model in (AllPredicate, AnyPredicate, ImpliesPredicate):
    _recursive_model.model_rebuild(_types_namespace={"Predicate": Predicate})


def check_predicate_bounds(value: object) -> None:
    """Pre-parse limits apply to each predicate tree, counting the root at depth 1."""
    pending = [(value, 1)]
    nodes = 0
    while pending:
        node, depth = pending.pop()
        nodes += 1
        if depth > 4 or nodes > 64:
            raise ValueError("predicate exceeds depth 4 or node count 64")
        if isinstance(node, ClosedModel):
            node = node.model_dump(mode="python")
        if not isinstance(node, dict):
            raise ValueError("predicate must be an object")
        for item in node.values():
            if isinstance(item, list) and len(item) > 16:
                raise ValueError("predicate lists may contain at most 16 entries")
        op = node.get("op")
        if op in ("all", "any"):
            children = node.get("children")
            if not isinstance(children, list) or not children:
                raise ValueError("composition requires nonempty children")
            pending.extend((child, depth + 1) for child in children)
        elif op == "implies":
            pending.extend((node.get(key), depth + 1) for key in ("antecedent", "consequent"))
        elif op not in ("eq", "in", "le", "ge", "exists", "unchanged"):
            raise ValueError("unknown predicate operator")


def parse_predicate(value: object) -> Predicate:
    check_predicate_bounds(value)
    return TypeAdapter(Predicate).validate_python(value)


def predicate_leaves(predicate: Predicate):
    """Yield typed leaf nodes in deterministic authored order."""
    if predicate.op in ("all", "any"):
        for child in predicate.children:
            yield from predicate_leaves(child)
    elif predicate.op == "implies":
        yield from predicate_leaves(predicate.antecedent)
        yield from predicate_leaves(predicate.consequent)
    else:
        yield predicate
