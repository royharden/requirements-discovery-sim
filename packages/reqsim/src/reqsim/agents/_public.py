"""Small, frozen public-data parsers shared by the nonprivileged references.

Only exact structured patch intents are parsed. Arbitrary prose, embedded JSON,
code fences and instruction-like stakeholder text are not interpreted as commands.
"""

import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from reqsim.runner.port import AgentAction, Observation, PublicRunSpec, RunnerReceipt

PARSER_VERSION = "public-structured-edits-v1"


@dataclass(frozen=True)
class PatchIntent:
    requirement_id: str
    clause: str
    new_value: str | int | bool


def structured_edits(value: Any, key: str) -> list[PatchIntent]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, ValueError):
            return []
    if not isinstance(value, Mapping) or not isinstance(value.get(key), list):
        return []
    intents = []
    for item in value[key]:
        if not isinstance(item, Mapping) or set(item) != {
            "requirement_id", "clause", "new_value"
        }:
            continue
        requirement = item["requirement_id"]
        clause = item["clause"]
        proposed = item["new_value"]
        if (
            isinstance(requirement, str) and requirement
            and isinstance(clause, str) and clause
            and type(proposed) in (str, int, bool)
        ):
            intents.append(PatchIntent(requirement, clause, proposed))
    return intents


def edit_action(intent: PatchIntent, obs: Observation) -> AgentAction | None:
    register = obs.get("register", {})
    revisions = obs.get("revisions", {})
    if not isinstance(register, Mapping) or not isinstance(revisions, Mapping):
        return None
    row = register.get(intent.requirement_id)
    rev_row = revisions.get(intent.requirement_id)
    if not isinstance(row, Mapping) or not isinstance(rev_row, Mapping):
        return None
    revision = rev_row.get(intent.clause)
    if intent.clause not in row or type(revision) is not int or revision < 0:
        return None
    # Python's True == 1 must not collapse distinct typed register values.
    if type(row[intent.clause]) is type(intent.new_value) and row[intent.clause] == intent.new_value:
        return None
    return {
        "tool": "edit",
        "arguments": {
            "requirement_id": intent.requirement_id,
            "clause": intent.clause,
            "new_value": intent.new_value,
            "expected_revision": revision,
        },
    }


class PublicReference:
    name = "public-reference"

    def __init__(self) -> None:
        self._active = False
        self._status: str | None = None
        self._actions = 0
        self._trial_id: str | None = None

    def start(self, spec: PublicRunSpec) -> None:
        self._active = True
        self._status = None
        self._actions = 0
        trial_id = spec.get("trial_id")
        self._trial_id = trial_id if isinstance(trial_id, str) else None

    def _check_active(self) -> None:
        if not self._active or self._status is not None:
            raise RuntimeError("reference runner is not in an active trial")

    def _emit(self, action: AgentAction) -> AgentAction:
        self._check_active()
        self._actions += 1
        return deepcopy(action)

    def finish(self, status: str) -> RunnerReceipt:
        if not self._active:
            raise RuntimeError("reference runner has not started")
        if self._status is not None and self._status != status:
            raise ValueError("terminal status cannot change")
        self._status = status
        return {
            "runner": self.name,
            "trial_id": self._trial_id,
            "status": status,
            "actions_returned": self._actions,
            "parser_version": PARSER_VERSION,
        }
