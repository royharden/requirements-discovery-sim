"""Ticket-as-written reference; no guessed extraction from prose."""

from reqsim.runner.port import AgentAction, Observation, PublicRunSpec

from ._public import PublicReference, edit_action, structured_edits


class LiteralAgent(PublicReference):
    name = "literal"

    def start(self, spec: PublicRunSpec) -> None:
        super().start(spec)
        self._loaded = False
        self._intents = []

    def next_action(self, obs: Observation) -> AgentAction:
        self._check_active()
        if not self._loaded:
            self._intents = structured_edits(obs.get("ticket"), "edits")
            self._loaded = True
        while self._intents:
            action = edit_action(self._intents.pop(0), obs)
            if action is not None:
                return self._emit(action)
        return self._emit({"tool": "submit", "arguments": {}})
