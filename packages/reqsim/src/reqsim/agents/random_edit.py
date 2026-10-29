"""Seeded legal edits sampled from public allowed values, never hidden gold."""

import random
from collections.abc import Mapping

from reqsim.runner.port import AgentAction, Observation, PublicRunSpec

from ._public import PatchIntent, PublicReference, edit_action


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
                    allowed = descriptor.get("allowed_values", [])
                    if not isinstance(allowed, list):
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
