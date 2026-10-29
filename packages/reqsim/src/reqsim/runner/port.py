"""Public runner seam. The controller alone applies actions and enforces limits.

This mapping adapter precedes integration with D1's public Pydantic models. A runner
receives no scenario spec, cell label, hidden IDs, grader, broker or filesystem tool.
"""

from collections.abc import Mapping
from copy import deepcopy
from typing import Any, Protocol, TypeAlias

AgentAction: TypeAlias = dict[str, Any]
Observation: TypeAlias = Mapping[str, Any]
PublicRunSpec: TypeAlias = Mapping[str, Any]
RunnerReceipt: TypeAlias = dict[str, Any]
TerminalStatus: TypeAlias = str


def project_model_observation(observation: object) -> dict:
    """Explicit D1/controller -> D4 mapping, retaining public field ownership.

    D1 fields live inside tool_schemas for D4's closed provider envelope. Unknown
    top-level inputs are refused rather than silently stripped of private labels.
    D4 recursively checks private keys immediately before provider dispatch.
    """
    if not isinstance(observation, Mapping):
        raise ValueError("public observation must be a mapping")
    allowed = {"ticket", "register", "revisions", "roles", "policy", "fields",
               "tool_schemas", "replies", "remaining"}
    required = {"ticket", "register", "revisions", "roles", "tool_schemas", "replies", "remaining"}
    if set(observation) - allowed or not required <= observation.keys():
        raise ValueError("unknown or incomplete public observation")
    result = deepcopy(dict(observation))
    result["remaining_caps"] = result.pop("remaining")
    if "fields" in result:
        fields = result.pop("fields")
        result["tool_schemas"]["fields"] = fields
        owners, lexicon = {}, {}
        for field in fields:
            ref = field["ref"]
            req, clause = ref["requirement_id"], ref["clause"]
            owners.setdefault(req, {})[clause] = field["owner"]
            lexicon.setdefault(req, {})[clause] = field["lexicon"]
        # Owners needed to address asks must survive the adaptation.
        if fields:
            result["tool_schemas"]["owners"] = owners
            result["tool_schemas"]["field_lexicon"] = lexicon
    return result


class ModelRunnerAdapter:
    """Select D4's startup grammar without changing reference/fixture runners."""

    def __init__(self, runner: Any, *, model: str):
        self.runner = runner
        self.model = model

    def start(self, spec: PublicRunSpec) -> None:
        selected = {key: deepcopy(spec[key]) for key in
                    ("trial_id", "seed", "prompt_hash", "schema_hash") if key in spec}
        selected.update(model=self.model, max_steps=30)
        self.runner.start(selected)

    def next_action(self, obs: Observation) -> AgentAction:
        return self.runner.next_action(obs)

    def finish(self, status: TerminalStatus) -> RunnerReceipt:
        return self.runner.finish(status)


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
