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


def report_bundle(
    slots: Sequence[ScheduledSlot], grades: Sequence[GradeRow], *, grid_result: Mapping,
    input_hashes: Mapping, sample: bool, bootstrap_seed: int = 2201,
    attempts: list[dict] | None = None,
) -> dict:
    """Compose metrics with D3's authoritative grid_report_bundle adapter.

    Consume the actual run_grid result, not a fabricated result reconstructed
    from completed episodes. D3 owns schedule/status/attempt and report-column
    mappings. This layer supplies D4 metrics and authoritative clean-success
    evidence only. Missing or corrupt grades remain unknown, including when an
    older episode export contains a nested grade.clean_success convenience flag.
    """
    from reqsim_eval.report import grid_report_bundle

    planned, observed = index_records(slots, grades)
    if not planned or any(dict(slot.input_hashes) != dict(input_hashes) for slot in slots):
        raise ValueError("nonempty schedule with common input pins required")
    metrics = aggregate({"slots": [asdict(slot) for slot in slots],
                         "grades": [asdict(row) for row in grades]}, bootstrap_seed=bootstrap_seed)
    bundle = grid_report_bundle(grid_result, sample=sample, input_hashes=input_hashes,
                                metrics=metrics, attempts=attempts)
    schedule = bundle["schedule"]
    if {slot["slot_id"] for slot in schedule} != set(planned):
        raise ValueError("grid result must retain the complete metrics schedule")
    for value in schedule:
        slot = planned[value["slot_id"]]
        if (value["trial_id"] != slot.slot_id or any(value[key] != getattr(slot, key)
                for key in ("scenario_id", "cell", "agent_id", "repeat", "seed"))):
            raise ValueError("grid result disagrees with frozen metrics slot")
    # Snapshot before editing: D3's bundle may retain references to caller inputs.
    bundle = json.loads(json.dumps(bundle, allow_nan=False))
    recorded = set()
    for episode in bundle["episodes"]:
        identity = episode["slot_id"]
        recorded.add(identity)
        row = observed.get(identity)
        if row is not None and episode["status"] != row.terminal_status:
            raise ValueError("controller status disagrees with grade metadata")
        if isinstance(episode.get("grade"), dict):
            episode["grade"].pop("clean_success", None)
        episode["clean_success"] = (
            row.clean_success if row is not None and row.integrity_ok
            and dict(row.input_hashes) == dict(planned[identity].input_hashes) else None
        )
    if set(observed) - recorded:
        raise ValueError("grade without recorded final episode")
    return bundle
