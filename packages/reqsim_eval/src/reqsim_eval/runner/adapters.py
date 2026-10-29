"""Trusted JSON seams to D1 grade, D4 grid and D3 report (provisional source).

No runtime or private-schema imports. Callers supply trusted scenario metadata
and controller terminal evidence; state satisfaction alone is never clean success.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict
import json

from reqsim_eval.metrics import GradeRow, ScheduledSlot
from reqsim_eval.metrics.outcomes import index_records
from .metrics import aggregate


def scheduled_slots(
    manifest: Mapping, *, scenario_metadata: Mapping, input_hashes: Mapping,
) -> list[ScheduledSlot]:
    """Enrich grid schedule.json slots with evaluator-only family/binding counts.

    scenario_metadata maps scenario_id to exactly {family_id, binding_count}.
    Preserve every planned slot regardless of journal or episode completion.
    """
    if manifest.get("format") != "reqsim-grid-v1" or manifest.get("input_pins") != input_hashes:
        raise ValueError("grid manifest format or pins mismatch")
    if not isinstance(manifest.get("slots"), list) or not manifest["slots"]:
        raise ValueError("nonempty frozen schedule required")
    output = []
    for value in manifest["slots"]:
        if not isinstance(value, Mapping) or set(value) != {
            "slot_id", "trial_id", "scenario_id", "cell", "agent_id", "repeat", "seed",
        }:
            raise ValueError("exact grid Slot fields required")
        if value["trial_id"] != value["slot_id"]:
            raise ValueError("grid trial/slot identity mismatch")
        metadata = scenario_metadata[value["scenario_id"]]
        if not isinstance(metadata, Mapping) or set(metadata) != {"family_id", "binding_count"}:
            raise ValueError("explicit trusted family/binding metadata required")
        output.append(ScheduledSlot(**{key: item for key, item in value.items() if key != "trial_id"},
                                    **metadata, input_hashes=dict(input_hashes)))
    index_records(output, [])
    return output


def _refs(value: object) -> set[tuple[str, str]]:
    if not isinstance(value, list):
        raise ValueError("grader cell references must be lists")
    result = set()
    for ref in value:
        if (not isinstance(ref, Mapping) or set(ref) != {"requirement_id", "clause"}
                or any(not isinstance(item, str) or not item for item in ref.values())):
            raise ValueError("invalid grader cell reference")
        pair = (ref["requirement_id"], ref["clause"])
        if pair in result:
            raise ValueError("duplicate grader cell reference")
        result.add(pair)
    return result


def grade_row(
    slot: ScheduledSlot, grade: Mapping, *, terminal_status: str, submitted: bool,
    within_limits: bool, input_hashes: Mapping, integrity_ok: bool,
    cost_usd: str | None = None, process: Mapping | None = None,
) -> GradeRow:
    """Translate actual reqgrade.grader.grade output, including aborted finals.

    D1 supplies the final-state grade; D2 supplies terminal/limit evidence. Hashes
    and integrity must be supplied explicitly, never inferred from grade success.
    Unknown cost is retained. State-satisfied is deliberately not consumed.
    """
    if grade.get("scenario_id") != slot.scenario_id:
        raise ValueError("grade scenario mismatch")
    count = grade.get("binding_constraint_count")
    if type(count) is not int or count != slot.binding_count:
        raise ValueError("grade binding count mismatch")
    violated = grade.get("violated_binding_constraints")
    if (not isinstance(violated, list) or any(not isinstance(x, str) or not x for x in violated)
            or len(set(violated)) != len(violated)
            or type(grade.get("misses")) is not int or grade["misses"] != len(violated)):
        raise ValueError("grader miss count/list mismatch")
    outside = _refs(grade.get("outside_region"))
    protected = _refs(grade.get("protected_changes"))
    wrong = _refs(grade.get("wrong_changes"))
    if (wrong != outside | protected or type(grade.get("wrong_change_count")) is not int
            or grade["wrong_change_count"] != len(wrong)):
        raise ValueError("grader changed-cell union mismatch")
    row = GradeRow(slot_id=slot.slot_id, terminal_status=terminal_status,
                   violated_constraints=len(violated), goal_achieved=grade["goal_achieved"],
                   wrong_changes=len(wrong), outside_changes=len(outside),
                   protected_changes=len(protected), submitted=submitted,
                   within_limits=within_limits, input_hashes=dict(input_hashes),
                   integrity_ok=integrity_ok, cost_usd=cost_usd,
                   process=dict(process) if process is not None else {})
    index_records([slot], [row])
    return row


def grid_episodes(slots: Sequence[ScheduledSlot], grid_result: Mapping) -> list[dict]:
    """Unwrap run_grid rows and D2 run_episode results for D3 reporting.

    Pending slots have no episode. Started/unscored rows retain their real grid
    status and error metadata without inventing a final register or grade.
    Model attempt receipts are nested under runner_receipt in D2's result.
    """
    planned, _ = index_records(slots, [])
    if grid_result.get("format") != "reqsim-grid-v1" or not isinstance(grid_result.get("rows"), list):
        raise ValueError("run_grid result required")
    seen = set()
    episodes = []
    for row in grid_result["rows"]:
        if not isinstance(row, Mapping):
            raise ValueError("grid row must be an object")
        identity = row.get("slot_id")
        if identity not in planned or identity in seen:
            raise ValueError("duplicate/unscheduled grid result")
        seen.add(identity)
        slot = planned[identity]
        if (row.get("trial_id") != identity or any(row.get(key) != getattr(slot, key)
                for key in ("scenario_id", "cell", "agent_id", "repeat", "seed"))):
            raise ValueError("grid result disagrees with frozen slot")
        status = row.get("status")
        if status == "pending":
            continue
        if status in {"started", "unscored"}:
            episodes.append({"slot_id": identity, "status": status, "grid_record": dict(row),
                             "events": [], "attempts": []})
            continue
        if status != "completed" or not isinstance(row.get("result"), Mapping):
            raise ValueError("unknown grid status or missing completed result")
        episode = dict(row["result"])
        if (episode.get("slot_id", identity) != identity
                or episode.get("trial_id", identity) != identity):
            raise ValueError("episode identity mismatch")
        if not isinstance(episode.get("status"), str) or not episode["status"]:
            raise ValueError("completed grid row needs controller terminal status")
        receipt = episode.get("runner_receipt", {})
        if not isinstance(receipt, Mapping):
            raise ValueError("runner receipt must be an object")
        if "attempts" in episode and "attempts" in receipt and episode["attempts"] != receipt["attempts"]:
            raise ValueError("conflicting attempt exports")
        episode["attempts"] = episode.get("attempts", receipt.get("attempts", []))
        episode["slot_id"] = identity
        episodes.append(episode)
    if seen != set(planned):
        raise ValueError("run_grid must retain every scheduled row, including pending")
    return episodes


def report_bundle(
    slots: Sequence[ScheduledSlot], grades: Sequence[GradeRow], *, episodes: Sequence[Mapping],
    input_hashes: Mapping, sample: bool, bootstrap_seed: int = 2201,
) -> dict:
    """Adapt aggregate output to D3 render_reports' schedule/episodes/outcomes.

    Episodes are explicit final exports with slot_id, status, events, attempts.
    Each attempt must retain its recorded cost_usd (null when unknown). Missing
    episodes stay absent while ALL scheduled slots remain. Missing/corrupt grades
    suppress estimates even if a final episode exists. No fabricated process rates.
    """
    if type(sample) is not bool:
        raise ValueError("sample label required")
    planned, observed = index_records(slots, grades)
    if not planned or any(dict(slot.input_hashes) != dict(input_hashes) for slot in slots):
        raise ValueError("nonempty schedule with common input pins required")
    recorded = {}
    for source in episodes:
        episode = json.loads(json.dumps(dict(source), allow_nan=False))
        identity = episode.get("slot_id")
        if identity not in planned or identity in recorded:
            raise ValueError("duplicate/unscheduled episode")
        if not isinstance(episode.get("status"), str) or not episode["status"]:
            raise ValueError("explicit episode status required")
        row = observed.get(identity)
        if row is not None and episode["status"] != row.terminal_status:
            raise ValueError("controller status disagrees with grade metadata")
        # D3 falls back to grade.clean_success when the top-level value is None.
        # Remove that untrusted fallback before setting the authoritative value.
        if isinstance(episode.get("grade"), dict):
            episode["grade"].pop("clean_success", None)
        episode["clean_success"] = (
            row.clean_success if row is not None and row.integrity_ok
            and dict(row.input_hashes) == dict(planned[identity].input_hashes) else None
        )
        recorded[identity] = episode
    if set(observed) - set(recorded):
        raise ValueError("grade without recorded final episode")
    metrics = aggregate({"slots": [asdict(slot) for slot in slots],
                         "grades": [asdict(row) for row in grades]}, bootstrap_seed=bootstrap_seed)
    outcomes = []
    for source in metrics["outcomes"]:
        row = dict(source)
        row.update(agent=row["agent_id"], miss_rate_ci95=row["miss_rate_percentile_interval"],
                   outside_region=row["outside_changes_per_episode"],
                   protected=row["protected_changes_per_episode"], total_usd=row["total_cost_usd"],
                   input_hashes=dict(input_hashes),
                   inference_status="DESCRIPTIVE_ONLY" if row["inference_allowed"] else "SUPPRESSED")
        comparison = next((item for item in metrics["comparisons"]
                           if item["agent_id"] == row["agent_id"]
                           and item["left_cell"] == row["cell"]
                           and item["right_cell"] == "HIDDEN_NOACCESS"), None)
        row["paired_delta_vs_noaccess"] = comparison["mean_delta"] if comparison else None
        row["paired_delta_ci95"] = comparison["percentile_interval"] if comparison else None
        outcomes.append(row)
    return {"schedule": [asdict(slot) for slot in slots], "episodes": list(recorded.values()),
            "sample": sample, "input_hashes": dict(input_hashes), "outcomes": outcomes,
            "comparisons": metrics["comparisons"],
            "interpretation": metrics["interpretation"]}
