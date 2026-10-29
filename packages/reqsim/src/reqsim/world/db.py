"""Transactional SQLite world with append-only canonical public events.

Construction source only: no connection is opened until SQLiteWorld is instantiated.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .canonical import Register, canonical_json, state_hash, validate_register


def _local_root() -> Path:
    raw = os.environ.get("LOCALAPPDATA")
    if not raw:
        raise ValueError("LOCALAPPDATA is required for a disk world")
    return Path(raw).resolve() / "PortfolioBuilder" / "reqsim"


def runtime_path(campaign: str, trial_id: str) -> Path:
    """Build a local-only path without creating directories or reading secrets."""
    for part in (campaign, trial_id):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", part):
            raise ValueError("campaign and trial id must be safe opaque path tokens")
    return _local_root() / campaign / f"{trial_id}.sqlite3"


def _connection_path(path: str | Path) -> str:
    if str(path) == ":memory:":
        return ":memory:"
    candidate = Path(path).resolve()
    root = _local_root().resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("world databases must be under LOCALAPPDATA/PortfolioBuilder/reqsim")
    if any("onedrive" in part.casefold() for part in candidate.parts):
        raise ValueError("world databases must never be inside OneDrive")
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return str(candidate)


class SQLiteWorld:
    """One isolated trial, CAS edits, and atomic state/event commits.

    The controller is the sole trusted caller. Public edit receipts contain no
    evaluator labels. Existing worlds reopen only with the same initial register.
    """

    def __init__(self, path: str | Path, initial_register: object | None = None) -> None:
        initial = None if initial_register is None else validate_register(initial_register)
        self._db = sqlite3.connect(_connection_path(path), isolation_level=None)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.execute("""CREATE TABLE IF NOT EXISTS world (
            singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
            initial_register TEXT NOT NULL, register_json TEXT NOT NULL,
            revisions_json TEXT NOT NULL, terminal INTEGER NOT NULL CHECK(terminal IN (0,1)))""")
        self._db.execute("""CREATE TABLE IF NOT EXISTS events (
            sequence INTEGER PRIMARY KEY, event_json TEXT NOT NULL)""")
        self._db.execute("""CREATE TRIGGER IF NOT EXISTS events_no_update
            BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'append-only events'); END""")
        self._db.execute("""CREATE TRIGGER IF NOT EXISTS events_no_delete
            BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'append-only events'); END""")
        with self._transaction():
            row = self._db.execute("SELECT initial_register FROM world WHERE singleton=1").fetchone()
            if row is None:
                if initial is None:
                    raise ValueError("new worlds require an initial register")
                revisions = {rid: {clause: 0 for clause in clauses} for rid, clauses in initial.items()}
                self._db.execute("INSERT INTO world VALUES (1,?,?,?,0)",
                                 (canonical_json(initial), canonical_json(initial), canonical_json(revisions)))
            elif initial is not None and canonical_json(initial) != row[0]:
                raise ValueError("reopened world initial register differs")

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        else:
            self._db.execute("COMMIT")

    def _state(self) -> tuple[Register, dict[str, dict[str, int]], bool]:
        row = self._db.execute("SELECT register_json,revisions_json,terminal FROM world WHERE singleton=1").fetchone()
        if row is None:
            raise ValueError("world has no initial state")
        return json.loads(row[0]), json.loads(row[1]), bool(row[2])

    def _append(self, kind: str, payload: Mapping[str, Any], before_hash: str,
                after_hash: str, terminal: bool) -> dict[str, Any]:
        row = self._db.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM events").fetchone()
        event = {"sequence": row[0], "kind": kind, "payload": dict(payload),
                 "before_hash": before_hash, "state_hash": after_hash, "terminal": terminal}
        self._db.execute("INSERT INTO events(sequence,event_json) VALUES (?,?)",
                         (event["sequence"], canonical_json(event)))
        return json.loads(canonical_json(event))

    @property
    def terminal(self) -> bool:
        return self._state()[2]

    def register(self) -> Register:
        return self._state()[0]

    def revisions(self) -> dict[str, dict[str, int]]:
        return self._state()[1]

    def record(self, kind: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Append a controller event without changing the register."""
        if type(kind) is not str or not kind or kind in {"edit", "submit"}:
            raise ValueError("reserved or empty event kind")
        with self._transaction():
            register, _, terminal = self._state()
            if terminal:
                raise ValueError("world is terminal")
            digest = state_hash(register)
            return self._append(kind, payload, digest, digest, False)

    def edit(self, requirement_id: str, clause: str, value: object,
             expected_revision: int) -> dict[str, Any]:
        """Compare-and-swap one existing cell; rejection also has an event."""
        with self._transaction():
            register, revisions, terminal = self._state()
            digest = state_hash(register)
            if terminal:
                return {"status": "denied", "reason": "terminal", "state_hash": digest}
            reason = None
            exists = (type(requirement_id) is str and type(clause) is str
                      and requirement_id in register and clause in register[requirement_id])
            if not exists:
                reason = "unknown_cell"
            elif type(expected_revision) is not int or expected_revision < 0:
                reason = "invalid_revision"
            elif type(value) not in (str, int, bool) or type(value) is not type(register[requirement_id][clause]):
                reason = "invalid_value_type"
            elif expected_revision != revisions[requirement_id][clause]:
                reason = "stale_revision"
            payload: dict[str, Any] = {"requirement_id": requirement_id, "clause": clause,
                                       "expected_revision": expected_revision,
                                       "status": "denied" if reason else "applied", "reason": reason}
            # Invalid types are retained as a reason, never serialized as arbitrary objects.
            if type(value) in (str, int, bool):
                payload["new_value"] = value
            if reason is None:
                register[requirement_id][clause] = value
                revisions[requirement_id][clause] += 1
                self._db.execute("UPDATE world SET register_json=?,revisions_json=? WHERE singleton=1",
                                 (canonical_json(register), canonical_json(revisions)))
            payload["revision"] = revisions[requirement_id][clause] if exists else None
            after = state_hash(register)
            event = self._append("edit", payload, digest, after, False)
            return {**payload, "state_hash": after, "event": event}

    def submit(self) -> dict[str, Any]:
        """Terminal transition; duplicates return the original event without writes."""
        with self._transaction():
            register, _, terminal = self._state()
            if terminal:
                row = self._db.execute("SELECT event_json FROM events ORDER BY sequence DESC LIMIT 1").fetchone()
                if row is None:
                    raise ValueError("terminal world lacks submit event")
                return json.loads(row[0])
            self._db.execute("UPDATE world SET terminal=1 WHERE singleton=1")
            digest = state_hash(register)
            return self._append("submit", {}, digest, digest, True)

    def events(self) -> list[dict[str, Any]]:
        return [json.loads(row[0]) for row in self._db.execute("SELECT event_json FROM events ORDER BY sequence")]

    def snapshot(self) -> dict[str, Any]:
        """A consistent JSON value; excludes live DB/WAL bytes and host paths."""
        with self._transaction():
            register, revisions, terminal = self._state()
            initial = self._db.execute("SELECT initial_register FROM world WHERE singleton=1").fetchone()[0]
            return {"schema_version": 1, "initial_register": json.loads(initial), "register": register,
                    "revisions": revisions, "state_hash": state_hash(register),
                    "events": self.events(), "terminal": terminal}

    def export_snapshot(self, destination: str | Path) -> Path:
        """Write a new immutable interchange file; never overwrite prior evidence."""
        content = canonical_json(self.snapshot()) + "\n"
        target = Path(destination)
        with target.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        return target

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> SQLiteWorld:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
