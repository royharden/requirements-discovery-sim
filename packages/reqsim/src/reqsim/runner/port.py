"""Public runner seam. The controller alone applies actions and enforces limits.

This mapping adapter precedes integration with D1's public Pydantic models. A runner
receives no scenario spec, cell label, hidden IDs, grader, broker or filesystem tool.
"""

from collections.abc import Mapping
from typing import Any, Protocol, TypeAlias

AgentAction: TypeAlias = dict[str, Any]
Observation: TypeAlias = Mapping[str, Any]
PublicRunSpec: TypeAlias = Mapping[str, Any]
RunnerReceipt: TypeAlias = dict[str, Any]
TerminalStatus: TypeAlias = str


class AgentRunner(Protocol):
    def start(self, spec: PublicRunSpec) -> None:
        """Reset all trial-local state; spec contains only public run metadata."""
        ...

    def next_action(self, obs: Observation) -> AgentAction:
        """Return exactly one tool call; never apply its effects."""
        ...

    def finish(self, status: TerminalStatus) -> RunnerReceipt:
        """Return runner diagnostics, not a grade or proof of clean success."""
        ...
