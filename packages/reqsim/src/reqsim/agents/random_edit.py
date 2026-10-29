"""Seeded edits from public enums or bounded type-only scalar alternatives."""

import random
from collections.abc import Mapping

from reqsim.runner.port import AgentAction, Observation, PublicRunSpec

from ._public import PatchIntent, PublicReference, edit_action


def _scalar_alternatives(value: str | int | bool) -> tuple[str | int | bool, ...]:
    """Use only the current public scalar; keep generated values small."""
    if type(value) is bool:
        return (not value,)
    if type(value) is int:
        lower, upper = -(2**31), 2**31 - 1
        if value < lower or value > upper:
            return (0,)
        return tuple(
            candidate for candidate in (value - 1, value + 1)
            if lower <= candidate <= upper
        )
    return ("edited" if value != "edited" else "",)


class RandomEditAgent(PublicReference):
    name = "random_edit"

    def __init__(self, seed: int = 0) -> None:
        super().__init__()
        if type(seed) is not int:
            raise ValueError("seed must be an integer")
        self._seed = seed

    def start(self, spec: PublicRunSpec) -> None:
        super().start(spec)
        seed = spec.get("seed", self._seed)
        if type(seed) is not int:
            raise ValueError("seed must be an integer")
        self._random = random.Random(seed)
        self._proposals = 0

    def next_action(self, obs: Observation) -> AgentAction:
        self._check_active()
        if self._proposals >= 8:
            return self._emit({"tool": "submit", "arguments": {}})
        schemas = obs.get("tool_schemas", {})
        fields = schemas.get("field_schema", {}) if isinstance(schemas, Mapping) else {}
        register = obs.get("register", {})
        candidates = []
        if isinstance(fields, Mapping):
            for requirement_id, clauses in sorted(
                (key, item) for key, item in fields.items() if isinstance(key, str)
            ):
                if not isinstance(requirement_id, str) or not isinstance(clauses, Mapping):
                    continue
                for clause, descriptor in sorted(
                    (key, item) for key, item in clauses.items() if isinstance(key, str)
                ):
                    if not isinstance(clause, str) or not isinstance(descriptor, Mapping):
                        continue
                    type_name = descriptor.get("type")
                    if not isinstance(type_name, str):
                        continue
                    expected_type = {
                        "str": str, "string": str,
                        "int": int, "integer": int,
                        "bool": bool, "boolean": bool,
                    }.get(type_name)
                    if expected_type is None:
                        continue
                    if "allowed_values" in descriptor or "enum" in descriptor:
                        allowed = descriptor.get("allowed_values", descriptor.get("enum"))
                        if not isinstance(allowed, list):
                            continue
                    else:
                        row = register.get(requirement_id) if isinstance(register, Mapping) else None
                        if not isinstance(row, Mapping) or clause not in row:
                            continue
                        current = row[clause]
                        if type(current) is not expected_type:
                            continue
                        allowed = _scalar_alternatives(current)
                    for value in allowed:
                        if type(value) is not expected_type:
                            continue
                        action = edit_action(PatchIntent(requirement_id, clause, value), obs)
                        if action is not None:
                            candidates.append(action)
        if not candidates:
            return self._emit({"tool": "submit", "arguments": {}})
        self._proposals += 1
        return self._emit(self._random.choice(candidates))
