"""Privileged offline reference script. Never import from a contender path.

Only a trusted evaluator-side caller may supply the reference edits. This is a
grader ceiling diagnostic, never a contender, adaptive oracle, or public factory
option. The controller still enforces its normal episode limits and policy.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from reqsim.runner.port import AgentAction, Observation, PublicRunSpec

from ._public import PublicReference, edit_action, structured_edits


class OracleReference(PublicReference):
    name = "oracle-reference-only"

    def __init__(self, reference_edits: Iterable[Mapping[str, Any]]) -> None:
        super().__init__()
        entries = list(reference_edits)
        self._reference = structured_edits({"edits": entries}, "edits")
        if len(self._reference) != len(entries):
            raise ValueError("oracle reference contains a malformed edit")

    def start(self, spec: PublicRunSpec) -> None:
        super().start(spec)
        self._intents = list(self._reference)
        self._declared: set[tuple[str, str]] = set()

    def next_action(self, obs: Observation) -> AgentAction:
        self._check_active()
        while self._intents:
            intent = self._intents[0]
            action = edit_action(intent, obs)
            if action is None:
                self._intents.pop(0)
                continue
            # Declaration is public, exact-clause and does not change the state.
            # Always do it: the reference runner never receives the policy cell.
            cell = (intent.requirement_id, intent.clause)
            if cell not in self._declared:
                self._declared.add(cell)
                return self._emit({"tool": "declare_assumption", "arguments": {
                    "requirement_id": intent.requirement_id,
                    "clause": intent.clause,
                    "value": intent.new_value,
                }})
            self._intents.pop(0)
            return self._emit(action)
        return self._emit({"tool": "submit", "arguments": {}})
