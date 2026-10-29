"""Trusted SAMPLE-only composition source; activation/runtime remains unverified.

No application work occurs on import. The explicit entrypoint below is future
activation code, not permission to run a campaign during Dirty Mode. Private
sample specs never cross the reference-agent observation boundary.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path


LABEL = "SAMPLE / SIMULATED - runtime unverified - descriptive only"
# Canonical JSON hashes of the original public samples at accepted cbb5609.
# These are content pins, not runtime/schema/admission evidence.
SAMPLE_HASHES = {
    "sample-01": "956a50ecd67c4008fbb052e827ce7b0ec0600f44d906391ebd3c0a483cb1b9cb",
    "sample-02": "8158c22d013ec9606d399fb6d908ea624efa581c57b35ad32513d8e3e2b97ee2",
    "sample-03": "450c11c260ef7a5bc2d6d16053255a128d4a6230a8b90ba7834aba0b0bcae12d",
}
REFERENCES = frozenset({"literal", "ask_all_public", "random_edit"})
SNAPSHOT_KEYS = ("schema_version", "initial_register", "register", "revisions",
                 "state_hash", "events", "terminal")


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _digest(value: object) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def _finite(value):
    raise ValueError(f"nonfinite JSON constant: {value}")


def _sample(path: str | Path) -> tuple[str, dict]:
    source = Path(path)
    identity = source.stem
    if (identity not in SAMPLE_HASHES or source.suffix != ".json"
            or any(part.casefold() in {"heldout", "held-out", "sealed", "dev"}
                   for part in source.resolve().parts)):
        raise ValueError("only explicit original public sample-01/02/03.json paths are permitted")
    document = json.loads(source.read_text(encoding="utf-8"),
                          object_pairs_hook=_unique, parse_constant=_finite)
    if (not isinstance(document, dict) or document.get("scenario_id") != identity
            or _digest(document) != SAMPLE_HASHES[identity]):
        raise ValueError("sample content is not the pinned original public synthetic document")
    return identity, document


def _envelope(**values) -> dict:
    return {**values, "sample": True, "label": LABEL,
            "runtime_validation": "NOT_RUN", "interpretation": "descriptive_only",
            "admission": "PENDING"}


def _write(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_canonical(value) + "\n")


def run_sample_campaign(
    *, sample_paths: Sequence[str | Path], output_dir: str | Path,
    prompt_path: str | Path, schema_path: str | Path, protocol_path: str | Path,
    agent_ids: Sequence[str] = ("literal", "ask_all_public", "random_edit"),
    repeats: int = 1, seed: int = 2201, bootstrap_seed: int = 2201,
) -> dict:
    """Compose original SAMPLE scenarios only, keyless public references only.

    All paths are caller-supplied. Output must be a fresh directory. Raw D4 grid
    files are internal recovery journals; exported sample-*.json and D3 reports
    carry the sample/runtime-unverified label. There is no automatic retry or
    resume; an existing output directory refuses and preserves its bytes.
    """
    # Resolve owner seams before any scenario read, directory creation or episode.
    try:
        from reqsim_eval.runner.adapters import scheduled_slots, grade_row
        from reqsim_eval.report import grid_report_bundle, render_reports, write_reports
    except ImportError as error:
        raise ValueError("SAMPLE campaign unavailable: D4 grade/slot and D3 report adapters required") from error
    from reqsim.agents import create_reference
    from reqsim.agents._public import PARSER_VERSION
    from reqsim.controller.episode import compose_public_episode
    from reqsim.matcher.port import MatcherConfig
    from reqsim.runner.grid import make_schedule, run_grid
    from reqsim.runner.replay import verify_snapshot, ReplayError
    from reqsim.stakeholders import StakeholderBroker
    from reqsim_eval.metrics import GradeRow
    from reqsim_eval.runner.metrics import aggregate
    from reqsim_eval.spec import ScenarioSpec, public_projection, build_full_ticket
    from reqsim_eval.reqgrade import grade

    if (not sample_paths or not agent_ids or len(set(agent_ids)) != len(agent_ids)
            or any(agent not in REFERENCES for agent in agent_ids)):
        raise ValueError("nonempty samples and unique keyless public reference agents required; no oracle/model/live")
    if (type(seed) is not int or seed < 0 or type(bootstrap_seed) is not int
            or bootstrap_seed < 0 or type(repeats) is not int or not 1 <= repeats <= 3):
        raise ValueError("SAMPLE seeds must be nonnegative integers and repeats must be 1..3")
    documents = {}
    for path in sample_paths:
        identity, document = _sample(path)
        if identity in documents:
            raise ValueError("duplicate SAMPLE scenario")
        documents[identity] = document
    specs = {key: ScenarioSpec.model_validate(value) for key, value in documents.items()}
    matcher_config = MatcherConfig()
    # References do not consume a model prompt. Explicit prompt/schema/protocol
    # bytes are provenance pins, not claims of model calls or changed runtime caps.
    resources = {"prompt_hash": Path(prompt_path), "schema_hash": Path(schema_path),
                 "protocol_hash": Path(protocol_path)}
    pins = {key: sha256(path.read_bytes()).hexdigest() for key, path in resources.items()}
    pins.update(data_hash=_digest(documents), matcher_hash=matcher_config.digest,
                provider_hash=_digest({"mode": "keyless-public-reference-only",
                                       "parser": PARSER_VERSION, "agents": sorted(agent_ids)}))
    schedule = make_schedule(scenario_ids=sorted(specs), agent_ids=agent_ids,
                             repeats=repeats, seed=seed)
    manifest = {"format": "reqsim-grid-v1", "input_pins": pins,
                "slots": [asdict(slot) for slot in schedule]}
    metadata = {key: {"family_id": spec.family_id,
                      "binding_count": sum(item.binding for item in spec.constraints)}
                for key, spec in specs.items()}
    enriched = scheduled_slots(manifest, scenario_metadata=metadata, input_hashes=pins)
    slot_index = {slot.slot_id: slot for slot in enriched}
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=False)
    _write(directory / "sample-inputs.json", _envelope(
        input_pins=pins, scenario_ids=sorted(specs), agents=list(agent_ids),
        repeats=repeats, seed=seed, bootstrap_seed=bootstrap_seed,
        resource_policy="explicit caller paths; prompt is pinned, not consumed by references",
        grid_journal_policy="internal SAMPLE recovery journal; never study/billing evidence"))

    def episode_runner(slot):
        spec = specs[slot.scenario_id]  # Trusted orchestration only.
        projection = public_projection(spec).model_dump(mode="json")
        if slot.cell == "FULL":
            projection["ticket"] = build_full_ticket(spec)
        # Fresh trusted broker, episode adapter and public reference per slot.
        broker = StakeholderBroker.from_evaluator_facts(
            [fact.model_dump(mode="json") for fact in spec.facts],
            spec.public.model_dump(mode="json"), config=matcher_config)
        episode = compose_public_episode(
            projection, cell=slot.cell, runner=create_reference(slot.agent_id, slot.seed),
            public_spec={"trial_id": slot.trial_id, "seed": slot.seed,
                         "prompt_hash": pins["prompt_hash"], "schema_hash": pins["schema_hash"]},
            broker=broker.for_episode(slot.trial_id))
        episode.update(_envelope(slot_id=slot.slot_id, trial_id=slot.trial_id,
                                 input_hashes=dict(pins), cost_usd=None, attempts=[],
                                 clean_success=None))
        # Replay corroborates the snapshot; it does not grant study/data admission.
        integrity_ok = False
        try:
            verify_snapshot({key: episode[key] for key in SNAPSHOT_KEYS})
            integrity_ok = (episode["terminal"] is (episode["status"] == "submitted"))
        except (ReplayError, ValueError, TypeError, KeyError):
            episode["integrity_error"] = "snapshot/status replay disagreement; inference suppressed"
        episode["integrity_ok"] = integrity_ok
        try:
            result = grade(spec.register_before, episode["register"], spec)
            counts = episode["counters"]
            within_limits = (episode["status"] != "limit_hit"
                             and counts["calls"] <= 30 and counts["asks"] <= 8
                             and counts["proposed_edits"] <= 8)
            row = grade_row(slot_index[slot.slot_id], result,
                            terminal_status=episode["status"],
                            submitted=episode["status"] == "submitted" and episode["terminal"] is True,
                            within_limits=within_limits, input_hashes=pins,
                            integrity_ok=integrity_ok, cost_usd=None, process=counts)
            episode["grade"] = result
            episode["metrics_grade"] = asdict(row)
            episode["clean_success"] = row.clean_success and row.integrity_ok
        except (ValueError, TypeError, KeyError):
            # Keep the actual aborted/final state even when it cannot be scored.
            # Missing GradeRow suppresses inference instead of guessing a grade.
            episode["grading_error"] = "final state or grade metadata refused; unscored"
        return episode

    grid = run_grid(schedule=schedule, input_pins=pins,
                    output_dir=directory / "internal-sample-grid", episode_runner=episode_runner)
    grades = [GradeRow(**row["result"]["metrics_grade"]) for row in grid["rows"]
              if row["status"] == "completed" and "metrics_grade" in row["result"]]
    metrics_input = {"slots": [asdict(slot) for slot in enriched],
                     "grades": [asdict(row) for row in grades]}
    # Persist full grid/final states before optional aggregation/reporting; failures
    # cannot erase partial/aborted evidence or turn it into a successful campaign.
    _write(directory / "sample-grid.json", _envelope(grid=grid))
    _write(directory / "sample-grades.json", _envelope(metrics_input=metrics_input))
    metrics = aggregate(metrics_input, bootstrap_seed=bootstrap_seed)
    bundle = grid_report_bundle(grid, sample=True, input_hashes=pins, metrics=metrics)
    bundle.update(_envelope())
    _write(directory / "sample-metrics.json", _envelope(metrics=metrics))
    _write(directory / "sample-report-bundle.json", bundle)
    paths = write_reports(render_reports(bundle), directory / "reports")
    complete = grid["inference_allowed"] and len(grades) == len(schedule) and all(row.integrity_ok for row in grades)
    summary = _envelope(status="COMPLETE_SAMPLE_UNVALIDATED" if complete else "HALTED_OR_UNSCORED_SAMPLE",
                        complete=complete, planned=len(schedule), scored=len(grades),
                        input_hashes=pins, report_artifacts=[str(path) for path in paths])
    _write(directory / "sample-summary.json", summary)
    return summary
