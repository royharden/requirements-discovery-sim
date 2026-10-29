"""Evaluator entrypoint; no side effects on import and lazy optional owners."""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path


def _read(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reqsim-eval")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "lint", "grade"):
        child = sub.add_parser(command)
        child.add_argument("spec", help="one original sample/dev private scenario JSON")
        if command == "lint":
            child.add_argument("--projection")
            child.add_argument("--exceptions")
        if command == "grade":
            child.add_argument("final", help="register JSON or export with final_register")
    for command in ("eval", "report", "verify", "relabel-export", "relabel-import"):
        child = sub.add_parser(command)
        child.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    try:
        if args.command in ("validate", "lint", "grade"):
            from reqsim_eval.spec import ScenarioSpec
            spec = ScenarioSpec.model_validate(_read(args.spec))
            if args.command == "validate":
                output = {"valid": True, "scenario_id": spec.scenario_id,
                          "contract": "provisional-source", "admission": "PENDING"}
            elif args.command == "lint":
                from reqsim_eval.lint import lint_scenario
                issues = lint_scenario(spec, _read(args.projection) if args.projection else None,
                                       _read(args.exceptions) if args.exceptions else None)
                output = {"issues": issues, "admission": "PENDING"}
                print(json.dumps(output, sort_keys=True, ensure_ascii=False))
                return 1 if issues else 0
            else:
                from reqsim_eval.reqgrade import grade
                final = _read(args.final)
                if "final_register" in final:
                    final = final["final_register"]
                output = grade(spec.register_before, final, spec)
            print(json.dumps(output, sort_keys=True, ensure_ascii=False))
            return 0
        # Reconciled owner entrypoints must be explicit; absence is never success.
        modules = {"eval": "reqsim_eval.metrics.cli", "report": "reqsim_eval.report.cli",
                   "verify": "reqsim_eval.integrity", "relabel-export": "reqsim_eval.diagnostics.cli",
                   "relabel-import": "reqsim_eval.diagnostics.cli"}
        module = importlib.import_module(modules[args.command])
        handler = getattr(module, "cli_main", None)
        if handler is None:
            raise ValueError(f"{args.command} CLI seam pending owner reconciliation")
        return int(handler(args.command, args.arguments))
    except (ValueError, OSError, ImportError, TypeError) as exc:
        print(json.dumps({"error": str(exc), "command": args.command}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
