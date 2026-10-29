"""Canonical public register interchange; never executes stored strings."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import TypeAlias

Scalar: TypeAlias = str | int | bool
Register: TypeAlias = dict[str, dict[str, Scalar]]


def canonical_json(value: object) -> str:
    """Return compact UTF-8 JSON text without timestamps or SQLite row ids."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def validate_register(value: object) -> Register:
    """Copy a closed scalar register, preserving bool versus integer types."""
    if not isinstance(value, Mapping):
        raise ValueError("register must be a mapping")
    result: Register = {}
    for requirement_id, clauses in value.items():
        if type(requirement_id) is not str or not requirement_id:
            raise ValueError("requirement ids must be non-empty strings")
        if not isinstance(clauses, Mapping):
            raise ValueError("requirement clauses must be a mapping")
        result[requirement_id] = {}
        for clause, scalar in clauses.items():
            if type(clause) is not str or not clause:
                raise ValueError("clause names must be non-empty strings")
            if type(scalar) not in (str, int, bool):
                raise ValueError("register values must be exactly str, int or bool")
            result[requirement_id][clause] = scalar
    return result


def state_hash(register: object) -> str:
    """Hash only the typed register, independent of order and event metadata."""
    return hashlib.sha256(canonical_json(validate_register(register)).encode("utf-8")).hexdigest()
