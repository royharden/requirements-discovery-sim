"""Keyless runtime entrypoint. Imports command implementations only on dispatch.

Construction phase: this source has not been executed. No command enables live
providers, reads credentials, invokes a shell, or starts a service.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path


def _read_json(path: str) -> dict:
    # User-selected public/export artifact only, never a credential search.
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("input must be a JSON object")
    return value


def _write_snapshot(path: str, snapshot: dict) -> None:
    from reqsim.world.canonical import canonical_json

    # Exclusive creation: immutable JSON exports; never copy a live SQLite WAL.
    with Path(path).open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(snapshot) + "\n")


def _verify_export(value: dict) -> dict:
    from reqsim.runner.replay import verify_snapshot

    # Controller exports add diagnostics to the world envelope. These extras
    # are NOT verified by replay; replay proves only the canonical world trace.
    core = {"schema_version", "initial_register", "register", "revisions", "state_hash", "events", "terminal"}
    diagnostics = {"status", "counters", "sample", "validation", "runner_receipt", "label", "grade"}
    if set(value) - core - diagnostics or not core.issubset(value):
        raise ValueError("unknown or incomplete final export envelope")
    return verify_snapshot({key: value[key] for key in core})


def _demo(out: str | None) -> dict:
    from reqsim.controller.episode import EpisodeController, run_episode
    from reqsim.runner.fixture import FixtureRunner
    from reqsim.world.db import SQLiteWorld

    # Original illustrative PUBLIC sample only. No private spec, grader or gold.
    world = SQLiteWorld(":memory:", {"delivery": {"skip_days": 3}})
    controller = EpisodeController(
        world, ticket={"text": "Allow skipping two days before dispatch.",
                       "edits": [{"requirement_id": "delivery", "clause": "skip_days", "new_value": 2}]},
        roles=[{"role_id": "operations", "responsibilities": ["delivery cutoff"]}],
        owners={"delivery": {"skip_days": "operations"}},
        field_lexicon={"skip_days": ["skip days", "delivery cutoff"]},
        field_schema={"delivery": {"skip_days": {"type": "integer", "allowed_values": [2, 3]}}},
        policy="Ask the public owner about the field or declare an exact-clause assumption before editing.",
        cell="ACCESS_GATED",
        broker=lambda role, text, turn, state: {
            "text": "SAMPLE: this reply adds no new fact.", "receipt": "sample-receipt-1", "disclosed_count": 0},
    )
    edit = {"tool": "edit", "arguments": {
        "requirement_id": "delivery", "clause": "skip_days", "new_value": 2, "expected_revision": 0}}
    runner = FixtureRunner([
        edit,
        {"tool": "ask", "arguments": {"role_id": "operations", "text": "What is the delivery cutoff?"}},
        edit,
        {"tool": "submit", "arguments": {}},
    ])
    result = run_episode(controller, runner, {"trial_id": "sample-opaque-1", "seed": 0})
    result["label"] = "SAMPLE / SIMULATED, not measured research"
    result["grade"] = "NOT_RUN: separate evaluator required"
    if out:
        _write_snapshot(out, result)
    world.close()
    return result


def _dispatch(module_name: str, argv: list[str]) -> int:
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        raise ValueError(f"command source seam unavailable: {module_name}; integration pending") from exc
    entry = getattr(module, "cli_main", None)
    if not callable(entry):
        raise ValueError(f"command adapter {module_name}.cli_main is pending integration")
    return int(entry(argv) or 0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reqsim", description="Requirements discovery simulation (runtime unverified)")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="original public sample; no model or grade")
    demo.add_argument("--offline", action="store_true", required=True)
    demo.add_argument("--out", help="new immutable JSON file")
    replay = commands.add_parser("replay", help="verify deterministic exported event history")
    replay.add_argument("snapshot")
    export = commands.add_parser("export-final", help="verify and export immutable final JSON")
    export.add_argument("snapshot")
    export.add_argument("--out", required=True)
    # Delegate option parsing to D4's command adapters, lazily.
    commands.add_parser("run", add_help=False)
    commands.add_parser("estimate", add_help=False)
    args, rest = parser.parse_known_args(argv)
    try:
        if args.command in {"run", "estimate"}:
            module = "reqsim.runner.grid" if args.command == "run" else "reqsim.runner.estimate"
            return _dispatch(module, rest)
        if rest:
            parser.error("unrecognized arguments: " + " ".join(rest))
        from reqsim.world.canonical import canonical_json
        if args.command == "demo":
            print("SAMPLE / SIMULATED, not measured research")
            print(canonical_json(_demo(args.out)))
        else:
            snapshot = _read_json(args.snapshot)
            verified = _verify_export(snapshot)
            if args.command == "export-final":
                _write_snapshot(args.out, snapshot)
            print(canonical_json({"status": "verified", "result": verified}))
        return 0
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"reqsim: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
