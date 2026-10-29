"""Record-only attempt journal, explicitly NOT a monetary reservation authority.

Caller supplies a fresh local path outside synced storage. One writer per journal.
On restart, a started record without a terminal record is ambiguous: never resend.
"""

from dataclasses import asdict, dataclass
from decimal import Decimal
import json
import os
from pathlib import Path
from typing import Protocol

from reqsim.providers.port import Usage


class LiveReservationUnavailable(RuntimeError):
    pass


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("duplicate journal JSON key")
        record[key] = value
    return record


def _reject_constant(value: str) -> None:
    raise ValueError("nonfinite journal JSON value")


@dataclass(frozen=True)
class PlannedAttempt:
    attempt_id: str
    trial_id: str
    step: int
    model: str
    parent_attempt_id: str | None = None


class Ledger(Protocol):
    def reserve(self, attempt: PlannedAttempt) -> object: ...
    def begin(self, attempt: PlannedAttempt) -> str: ...
    def settle(self, attempt_id: str, usage: Usage | None) -> None: ...


class RecordOnlyLedger:
    """Durable diagnostics for fake adapters; never authorizes a real dispatch."""

    mode = "record-only"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._events: list[dict] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line:
                    raise ValueError("empty journal record; reconciliation required")
                event = json.loads(line, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
                self._validate_event(event)
                self._events.append(event)

    def reserve(self, attempt: PlannedAttempt) -> object:
        raise LiveReservationUnavailable(
            "S3 adoption/conformance pending; record-only ledger cannot reserve money"
        )

    def _validate_event(self, event: dict) -> None:
        if not isinstance(event, dict):
            raise ValueError("journal record must be an object")
        # Python's JSON decoder can turn exponent overflow (1e999) into infinity
        # without invoking parse_constant. Recovery must apply the write boundary too.
        json.dumps(event, allow_nan=False)
        if event.get("kind") not in {"started", "settled", "unknown"}:
            raise ValueError("unknown journal event")
        fields = {
            "started": {"kind", "attempt_id", "planned"},
            "settled": {"kind", "attempt_id", "usage", "cost_usd", "simulated"},
            "unknown": {"kind", "attempt_id", "reason", "cost_usd"},
        }
        if set(event) != fields[event["kind"]]:
            raise ValueError("journal event fields disagree with record-only contract")
        if not isinstance(event.get("attempt_id"), str) or not event["attempt_id"]:
            raise ValueError("missing attempt identity")
        previous = self.events_for(event["attempt_id"])
        if event["kind"] == "started":
            if previous:
                raise ValueError("duplicate start")
            planned = PlannedAttempt(**event["planned"])
            if planned.attempt_id != event["attempt_id"]:
                raise ValueError("planned identity mismatch")
            self._validate_plan(planned)
        elif len(previous) != 1 or previous[0]["kind"] != "started":
            raise ValueError("terminal record without exactly one start")
        elif event["kind"] == "settled":
            if event["simulated"] is not True:
                raise ValueError("record-only settlement must remain simulated")
            if event.get("usage") is not None:
                Usage(**event["usage"])
            if event.get("cost_usd") is not None:
                raise ValueError("record-only journal must not claim priced cost")
        elif (event["cost_usd"] is not None or not isinstance(event["reason"], str)
              or not event["reason"]):
            raise ValueError("unknown settlement requires reason and unknown cost")

    def _validate_plan(self, attempt: PlannedAttempt) -> None:
        if any(not isinstance(value, str) or not value for value in (attempt.trial_id, attempt.model)):
            raise ValueError("trial and model identities required")
        if type(attempt.step) is not int or attempt.step < 0:
            raise ValueError("invalid logical step")
        if attempt.parent_attempt_id is not None:
            # There is no proven-nondispatch evidence authority in this adapter.
            raise LiveReservationUnavailable("retry dispatch deferred; no nondispatch proof")

    def _append(self, event: dict) -> None:
        self._validate_event(event)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        self._events.append(event)

    def events_for(self, attempt_id: str) -> tuple[dict, ...]:
        # Diagnostics callers cannot mutate the recovery state through returned dicts.
        return tuple(json.loads(json.dumps(event)) for event in self._events
                     if event["attempt_id"] == attempt_id)

    def begin(self, attempt: PlannedAttempt) -> str:
        self._append({"kind": "started", "attempt_id": attempt.attempt_id, "planned": asdict(attempt)})
        return attempt.attempt_id

    def settle(self, attempt_id: str, usage: Usage | None) -> None:
        event = {
            "kind": "settled", "attempt_id": attempt_id,
            "usage": asdict(usage) if usage is not None else None,
            "cost_usd": None, "simulated": True,
        }
        previous = self.events_for(attempt_id)
        if previous and previous[-1] == event:
            return
        self._append(event)

    def mark_unknown(self, attempt_id: str, reason: str) -> None:
        event = {"kind": "unknown", "attempt_id": attempt_id, "reason": reason, "cost_usd": None}
        if self.events_for(attempt_id) and self.events_for(attempt_id)[-1] == event:
            return
        self._append(event)

    @property
    def ambiguous_attempts(self) -> tuple[str, ...]:
        return tuple(sorted({event["attempt_id"] for event in self._events
                             if self.events_for(event["attempt_id"])[-1]["kind"] in {"started", "unknown"}}))

    @property
    def total_cost_usd(self) -> Decimal | None:
        # No authority has priced these attempts. Unknown is never coerced to zero.
        return None
