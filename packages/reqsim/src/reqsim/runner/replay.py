"""Pure replay of public snapshots; no database, agents, grader or broker."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from reqsim.world.canonical import canonical_json, state_hash, validate_register


class ReplayError(ValueError):
    """An exported sequence does not describe its claimed canonical state."""


def replay_events(initial_register: object, events: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Reconstruct successful CAS effects and validate every state boundary.

    Controller-only events do not change the register. This verifies the trace,
    not whether a question matched a fact or the controller enforced a policy.
    """
    register = validate_register(initial_register)
    revisions = {rid: {clause: 0 for clause in clauses} for rid, clauses in register.items()}
    terminal = False
    retained: list[dict[str, Any]] = []
    event_keys = {"sequence", "kind", "payload", "before_hash", "state_hash", "terminal"}
    for expected_sequence, event in enumerate(events, 1):
        if not isinstance(event, Mapping) or set(event) != event_keys:
            raise ReplayError("event envelope is not schema version 1")
        if type(event["sequence"]) is not int or event["sequence"] != expected_sequence:
            raise ReplayError("event sequence is not contiguous")
        if terminal:
            raise ReplayError("event after terminal submit")
        if type(event["kind"]) is not str or not event["kind"]:
            raise ReplayError("invalid event kind")
        payload = event["payload"]
        if not isinstance(payload, Mapping):
            raise ReplayError("event payload must be an object")
        if event["before_hash"] != state_hash(register):
            raise ReplayError("before-state hash mismatch")
        if event["kind"] == "edit":
            rid, clause = payload.get("requirement_id"), payload.get("clause")
            exists = (type(rid) is str and type(clause) is str
                      and rid in register and clause in register[rid])
            proposed = payload.get("new_value")
            expected = payload.get("expected_revision")
            if not exists:
                reason = "unknown_cell"
            elif type(expected) is not int or expected < 0:
                reason = "invalid_revision"
            elif type(proposed) not in (str, int, bool) or type(proposed) is not type(register[rid][clause]):
                reason = "invalid_value_type"
            elif expected != revisions[rid][clause]:
                reason = "stale_revision"
            else:
                reason = None
            if payload.get("status") != ("denied" if reason else "applied") or payload.get("reason") != reason:
                raise ReplayError("edit result disagrees with CAS rules")
            if reason is None:
                register[rid][clause] = proposed
                revisions[rid][clause] += 1
            revision = revisions[rid][clause] if exists else None
            if payload.get("revision") != revision or (revision is not None and type(payload.get("revision")) is not int):
                raise ReplayError("edit revision mismatch")
        elif event["kind"] == "submit":
            if payload:
                raise ReplayError("submit payload must be empty")
            terminal = True
        if type(event["terminal"]) is not bool or event["terminal"] != terminal:
            raise ReplayError("terminal marker mismatch")
        if event["state_hash"] != state_hash(register):
            raise ReplayError("after-state hash mismatch")
        # Roundtrip both validates JSON data and prevents reference sharing.
        retained.append(json.loads(canonical_json(dict(event))))
    return {"schema_version": 1, "initial_register": validate_register(initial_register),
            "register": register, "revisions": revisions, "state_hash": state_hash(register),
            "events": retained, "terminal": terminal}


def verify_snapshot(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Reject final-register/revision/terminal drift from the recorded effects."""
    keys = {"schema_version", "initial_register", "register", "revisions", "state_hash", "events", "terminal"}
    if set(snapshot) != keys or type(snapshot["schema_version"]) is not int or snapshot["schema_version"] != 1:
        raise ReplayError("snapshot envelope is not schema version 1")
    if not isinstance(snapshot["events"], list):
        raise ReplayError("events must be a list")
    replayed = replay_events(snapshot["initial_register"], snapshot["events"])
    for key in ("register", "revisions", "state_hash", "terminal"):
        if canonical_json(snapshot[key]) != canonical_json(replayed[key]):
            raise ReplayError(f"snapshot {key} disagrees with replay")
    return replayed
