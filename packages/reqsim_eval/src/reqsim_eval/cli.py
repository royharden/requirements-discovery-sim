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
            child.add_argument("--questions", help="gold question array for this scenario")
        if command == "grade":
            child.add_argument("final", help="register JSON or export with final_register")
    corpus = sub.add_parser("lint-corpus", help="check complete synthetic dev corpus")
    corpus.add_argument("catalog", help="dev catalog; scenarios/ and projections/ are siblings")
    corpus.add_argument("--questions", required=True)
    corpus.add_argument("--witnesses", required=True)
    corpus.add_argument("--exceptions")
    for command in ("eval", "report", "verify", "relabel-export", "relabel-import"):
        child = sub.add_parser(command)
        child.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    try:
        if args.command == "lint-corpus":
            from reqsim_eval.spec import ScenarioSpec
            from reqsim_eval.lint import lint_corpus
            root = Path(args.catalog).parent
            scenario_files = sorted((root / "scenarios").glob("*.json"))
            projection_files = sorted((root / "projections").glob("*.json"))
            scenarios = [ScenarioSpec.model_validate(_read(str(path))) for path in scenario_files]
            projections = {path.stem: _read(str(path)) for path in projection_files}
            questions, witnesses = _read(args.questions), _read(args.witnesses)
            if not isinstance(questions, list) or not isinstance(witnesses, list):
                raise ValueError("questions and witnesses must be JSON arrays")
            issues = lint_corpus(scenarios, questions, witnesses, _read(args.catalog), projections,
                                 _read(args.exceptions) if args.exceptions else None)
            print(json.dumps({"issues": issues, "admission": "PENDING"}, sort_keys=True, ensure_ascii=False))
            return 1 if issues else 0
        if args.command in ("validate", "lint", "grade"):
            from reqsim_eval.spec import ScenarioSpec
            spec = ScenarioSpec.model_validate(_read(args.spec))
            if args.command == "validate":
                output = {"valid": True, "scenario_id": spec.scenario_id,
                          "contract": "provisional-source", "admission": "PENDING"}
            elif args.command == "lint":
                from reqsim_eval.lint import lint_matcher_questions, lint_scenario
                issues = lint_scenario(spec, _read(args.projection) if args.projection else None,
                                       _read(args.exceptions) if args.exceptions else None)
                if args.questions:
                    questions = _read(args.questions)
                    if not isinstance(questions, list):
                        raise ValueError("questions must be a JSON array")
                    issues.extend(lint_matcher_questions(questions, [spec], minimum=0))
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
