"""Closed public tool adapter. No private specification is accepted here.

The JSON mapping seam is provisional until D1's Pydantic projection is integrated.
This module validates the closed action grammar before any effect is applied.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

TOOLS = {
    "read_ticket": (), "read_register": (), "read_policy": (),
    "list_stakeholders": (), "submit": (),
    "ask": ("role_id", "text"),
    "edit": ("requirement_id", "clause", "new_value", "expected_revision"),
    "declare_assumption": ("requirement_id", "clause", "value"),
}


class InvalidAction(ValueError):
    """A model output failed the public action grammar."""


def decode_output(raw: object) -> object:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise InvalidAction("output must be one JSON action") from exc
    return raw


def recognizable_tool(raw: object) -> str | None:
    """Recognize a name before validating arguments so failed attempts count."""
    try:
        action = decode_output(raw)
    except InvalidAction:
        return None
    if isinstance(action, Mapping) and isinstance(action.get("tool"), str):
        return action["tool"]
    return None


def parse_action(raw: object) -> tuple[str, dict[str, Any]]:
    action = decode_output(raw)
    if not isinstance(action, Mapping) or set(action) != {"tool", "arguments"}:
        raise InvalidAction("action keys must be tool and arguments")
    tool = action["tool"]
    if not isinstance(tool, str) or tool not in TOOLS:
        raise InvalidAction("unknown tool")
    args = action["arguments"]
    if not isinstance(args, Mapping) or set(args) != set(TOOLS[tool]):
        raise InvalidAction("arguments must exactly match the public tool schema")
    args = dict(args)
    for name in ("role_id", "text", "requirement_id", "clause"):
        if name in args and (not isinstance(args[name], str) or not args[name].strip()):
            raise InvalidAction(f"{name} must be a nonempty string")
    if "expected_revision" in args:
        revision = args["expected_revision"]
        if type(revision) is not int or revision < 0:
            raise InvalidAction("expected_revision must be a nonnegative integer")
    for name in ("new_value", "value"):
        if name in args and type(args[name]) not in (str, int, bool):
            raise InvalidAction(f"{name} must be a typed scalar")
    return tool, args


def tool_schemas(field_schema: Mapping, field_lexicon: Mapping) -> dict:
    return {
        "actions": {name: {"required": list(args), "additionalProperties": False}
                    for name, args in TOOLS.items()},
        "field_schema": dict(field_schema), "field_lexicon": dict(field_lexicon),
    }
