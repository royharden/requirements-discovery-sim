"""Authored public action playback; fixture use is SAMPLE, never measured data."""

from collections.abc import Iterable, Mapping
from copy import deepcopy
from typing import Any

from .port import AgentAction, Observation, PublicRunSpec, RunnerReceipt


class FixtureRunner:
    def __init__(self, actions: Iterable[Mapping[str, Any]]) -> None:
        # Preserve malformed fixtures too: the controller must account for them.
        self._actions = deepcopy(list(actions))
        self._cursor = 0
        self._finished: str | None = None
        self._started = False

    def start(self, spec: PublicRunSpec) -> None:
        self._cursor = 0
        self._finished = None
        self._started = True

    def next_action(self, obs: Observation) -> AgentAction:
        if not self._started or self._finished is not None:
            raise RuntimeError("fixture runner is not in an active trial")
        if self._cursor >= len(self._actions):
            return {"tool": "submit", "arguments": {}}
        action = deepcopy(self._actions[self._cursor])
        self._cursor += 1
        return dict(action)

    def finish(self, status: str) -> RunnerReceipt:
        if not self._started:
            raise RuntimeError("fixture runner has not started")
        if self._finished is not None and self._finished != status:
            raise ValueError("terminal status cannot change")
        self._finished = status
        return {
            "runner": "fixture",
            "sample": True,
            "status": status,
            "authored_actions_consumed": self._cursor,
            "authored_actions_total": len(self._actions),
        }
