"""Evaluator entrypoint; no side effects on import and lazy optional owners."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path, PurePosixPath


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _finite(value):
    raise ValueError(f"nonfinite JSON constant: {value}")


def _read(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"),
                      object_pairs_hook=_unique, parse_constant=_finite)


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
    for command in ("eval", "metrics"):
        child = sub.add_parser(command)
        child.add_argument("input", help="explicit D4 slots/grades JSON")
        child.add_argument("--bootstrap-seed", type=int, default=2201)
    report = sub.add_parser("report")
    report.add_argument("input", help="explicit frozen D3 report bundle JSON")
    report.add_argument("--output", required=True, help="new report directory; never overwrite")
    report.add_argument("--readme", help="optional README with explicit metric markers")
    report.add_argument("--expected-numbers", help="explicit string-to-string metric map")
    verify = sub.add_parser("verify")
    verify.add_argument("root", help="explicit immutable bundle directory")
    verify.add_argument("--manifest-name", default="MANIFEST.sha256")
    campaign = sub.add_parser("sample-campaign", help="SAMPLE-only keyless trusted evaluator composition")
    campaign.add_argument("--sample", action="append", required=True, help="original sample-NN.json; repeat for multiple")
    campaign.add_argument("--output", required=True, help="fresh SAMPLE output directory")
    campaign.add_argument("--prompt", required=True, help="explicit resource pin; no model prompt is dispatched")
    campaign.add_argument("--schema", required=True, help="explicit public schema artifact path")
    campaign.add_argument("--protocol", required=True, help="explicit protocol resource path; caps stay fixed")
    campaign.add_argument("--agent", action="append", choices=("literal", "ask_all_public", "random_edit"))
    campaign.add_argument("--repeats", type=int, default=1)
    campaign.add_argument("--seed", type=int, default=2201)
    campaign.add_argument("--bootstrap-seed", type=int, default=2201)
    # Relabeling needs an appointed labeling workflow and private-map custody.
    # Keep these advertised commands as explicit refusals until that grant exists.
    for command in ("relabel-export", "relabel-import"):
        sub.add_parser(command)
    args = parser.parse_args(argv)
    try:
        if args.command == "sample-campaign":
            from reqsim_eval.runner.campaign import run_sample_campaign
            summary = run_sample_campaign(
                sample_paths=args.sample, output_dir=args.output, prompt_path=args.prompt,
                schema_path=args.schema, protocol_path=args.protocol,
                agent_ids=args.agent or ("literal", "ask_all_public", "random_edit"),
                repeats=args.repeats, seed=args.seed, bootstrap_seed=args.bootstrap_seed)
            print(json.dumps(summary, sort_keys=True, allow_nan=False))
            return 0 if summary["complete"] else 1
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
        if args.command in ("eval", "metrics"):
            from reqsim_eval.runner.metrics import metrics_main
            return metrics_main([args.input, "--bootstrap-seed", str(args.bootstrap_seed)])
        if args.command == "report":
            from reqsim_eval.report import load_export, render_reports, write_reports, check_readme_numbers
            if bool(args.readme) != bool(args.expected_numbers):
                raise ValueError("--readme and --expected-numbers must be supplied together")
            if args.readme:
                expected = _read(args.expected_numbers)
                if not isinstance(expected, dict) or any(
                    not isinstance(key, str) or not isinstance(value, str)
                    for key, value in expected.items()
                ):
                    raise ValueError("expected numbers must be an explicit string-to-string map")
                issues = check_readme_numbers(Path(args.readme).read_text(encoding="utf-8"), expected)
                if issues:
                    print(json.dumps({"issues": issues, "command": "report"}, sort_keys=True))
                    return 1
            outputs = write_reports(render_reports(load_export(args.input)), args.output)
            print(json.dumps({"artifacts": [str(path) for path in outputs],
                              "runtime_validation": "NOT_ASSERTED"}, sort_keys=True))
            return 0
        if args.command == "verify":
            from reqsim_eval.integrity import load_manifest, verify_manifest
            name = args.manifest_name
            if (not name or "\\" in name or ":" in name or PurePosixPath(name).is_absolute()
                    or any(part in ("", ".", "..") for part in name.split("/"))
                    or any(ord(char) < 32 for char in name)):
                raise ValueError("manifest-name must be a safe POSIX relative path")
            result = verify_manifest(args.root, load_manifest(Path(args.root) / name), manifest_name=name)
            print(json.dumps({"ok": result.ok, "checked_files": result.checked_files,
                              "issues": [asdict(issue) for issue in result.issues],
                              "admission": "PENDING"}, sort_keys=True))
            return 0 if result.ok else 1
        raise ValueError(f"{args.command} unavailable: appointed relabel workflow and private-map custody required")
    except (ValueError, OSError, ImportError, TypeError) as exc:
        print(json.dumps({"error": str(exc), "command": args.command}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
