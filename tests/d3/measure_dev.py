"""Run authored DEV questions through the actual broker, preserving floor failures.

Usage: python tests/d3/measure_dev.py --out <new local JSON file>
Not a held-out opening, independent validation or study admission.
"""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from reqsim.stakeholders import BrokerState, StakeholderBroker
from reqsim.matcher import MatcherConfig
from reqsim_eval.matcher_eval import evaluate_questions
from reqsim_eval.diagnostics import fixed_trajectory_substitution


def measure(root, config=None):
    config = config or MatcherConfig()
    questions = json.loads((root / "data/dev/matcher-questions.json").read_text(encoding="utf-8"))
    scenarios = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in (root / "data/dev/scenarios").glob("*.json")}
    owners = {f["fact_id"]: f["role_id"] for spec in scenarios.values() for f in spec["facts"]}
    paths = [root / "data/dev/matcher-questions.json", *sorted((root / "data/dev/scenarios").glob("*.json"))]
    output = {"scope": "authored DEV only; no admission", "config": asdict(config), "input_hashes": {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}, "matchers": {}}
    for name in ("bm25", "keyword"):
        brokers = {key: StakeholderBroker.from_evaluator_facts(spec["facts"], spec["public"], baseline=name, config=config) for key, spec in scenarios.items()}
        rows, trajectories = [], []
        for question in questions:
            state = BrokerState("dev-question-" + question["question_id"])
            # DEV input explicitly provides trusted prior disclosures, never made public.
            state.disclosed.update(question["previously_disclosed"])
            brokers[question["scenario_id"]].ask(question["role_id"], question["text"], question["logical_turn"], state)
            selected = state.private_events[-1]["disclosed_fact_ids"]
            row = dict(question_id=question["question_id"], role_id=question["role_id"], category=question["category"], gold_fact_ids=question["gold_fact_ids"], selected_fact_ids=selected)
            rows.append(row)
            trajectories.append(dict(row, episode_id=state.episode_id, logical_turn=question["logical_turn"]))
        output["matchers"][name] = dict(config_hash=next(iter(brokers.values())).config.digest, metrics=evaluate_questions(rows, matcher=name, split="dev", fact_owners=owners), diagnostic=fixed_trajectory_substitution(trajectories))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--legacy", action="store_true", help="reproduce v1 global .5 threshold")
    args = parser.parse_args()
    result = measure(Path(__file__).resolve().parents[2], MatcherConfig(version="matcher-v1", role_thresholds=(), stopwords=("a", "an", "the", "is", "are", "what", "which", "please")) if args.legacy else None)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
    for name, measured in result["matchers"].items():
        print(name, json.dumps(measured["metrics"]["overall"], sort_keys=True))
    raise SystemExit(0 if all(v["metrics"]["overall"]["floors"]["status"] == "PASS" for v in result["matchers"].values()) else 2)
