"""Explicit trusted adapters for D4's provisional grid and metrics JSON exports.

No runtime/grid imports, grading, inference, ledger reads or resource discovery.
The caller freezes each input and supplies recorded attempts, including failures.
"""

from typing import Any, Mapping

from .render import ReportInputError, _identifier, _index, _json, _rows


def grid_report_bundle(
    grid: Mapping[str, Any], *, sample: bool, input_hashes: Mapping[str, str],
    metrics: Mapping[str, Any] | None = None,
    attempts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convert run_grid() rows and aggregate() output to render_reports input.

    Attempts are flat frozen ledger exports with explicit trial_id/attempt_id and
    cost_usd. None means no attempt evidence supplied, never a zero-cost campaign.
    A pending slot has no episode; started/unscored slots retain their status and
    any recorded attempts. Completed grid status alone never implies submission.
    """
    if grid.get("format") != "reqsim-grid-v1" or type(sample) is not bool:
        raise ReportInputError("expected reqsim-grid-v1 and explicit sample boolean")
    rows = _rows(grid.get("rows"), "grid rows")
    _index(rows, "grid")
    if type(grid.get("planned")) is not int or grid["planned"] != len(rows):
        raise ReportInputError("grid planned count disagrees with retained rows")
    schedule, episodes = [], []
    by_trial: dict[str, list[dict[str, Any]]] = {}
    trials = set()
    for row in rows:
        trial = row.get("trial_id")
        if not isinstance(trial, str) or not trial or trial in trials:
            raise ReportInputError("grid requires unique nonempty trial_id values")
        trials.add(trial)
    seen_attempts = set()
    for attempt in _rows([] if attempts is None else attempts, "attempts"):
        trial, identity = attempt.get("trial_id"), attempt.get("attempt_id")
        if trial not in trials or not isinstance(identity, str) or not identity or identity in seen_attempts:
            raise ReportInputError("attempt must uniquely identify a scheduled trial")
        seen_attempts.add(identity)
        by_trial.setdefault(trial, []).append(attempt)
    for row in rows:
        slot = {key: row[key] for key in (
            "slot_id", "trial_id", "scenario_id", "cell", "agent_id", "repeat", "seed"
        ) if key in row}
        if len(slot) != 7:
            raise ReportInputError("grid row lacks Slot fields")
        status = row.get("status")
        if status not in {"pending", "started", "unscored", "completed"}:
            raise ReportInputError("unknown grid slot status")
        slot["grid_status"] = status
        schedule.append(slot)
        recorded_attempts = by_trial.get(slot["trial_id"], [])
        if status == "pending":
            if recorded_attempts:
                raise ReportInputError("pending slot has attempt evidence; reconcile campaign")
            continue
        if status == "completed":
            result = row.get("result")
            if not isinstance(result, dict):
                raise ReportInputError("completed grid slot needs result mapping")
            if any(key in result and result[key] != slot[key] for key in ("slot_id", "trial_id")):
                raise ReportInputError("grid result identity disagrees with schedule")
            episode = dict(result)
            # Preserve the raw result while making wrapper metadata unambiguous.
            episode["grid_result"] = result
            episode.setdefault("status", "UNKNOWN")
        else:
            episode = {"status": status, "grid_record": row}
        if attempts is not None and "attempts" in episode:
            raise ReportInputError("choose embedded or separate attempt exports, not both")
        if attempts is not None:
            episode["attempts"] = recorded_attempts
        episode.update(slot_id=_identifier(slot), trial_id=slot["trial_id"], grid_status=status)
        episodes.append(episode)
    outcomes, comparisons = [], []
    if metrics is not None:
        if metrics.get("schema") != "reqsim-metrics-provisional-v1":
            raise ReportInputError("unknown metrics schema")
        comparisons = _rows(metrics.get("comparisons"), "comparisons")
        seen_groups = set()
        groups = {(slot["agent_id"], slot["cell"]) for slot in schedule}
        seen_pairs = set()
        for pair in comparisons:
            identity = (pair.get("agent_id"), pair.get("left_cell"), pair.get("right_cell"))
            if (identity in seen_pairs or identity[1] == identity[2]
                    or (identity[0], identity[1]) not in groups or (identity[0], identity[2]) not in groups
                    or pair.get("direction") != "left_minus_right"
                    or type(pair.get("inference_allowed")) is not bool):
                raise ReportInputError("invalid, duplicate or unscheduled comparison")
            seen_pairs.add(identity)
        for source in _rows(metrics.get("outcomes"), "outcomes"):
            group = (source.get("agent_id"), source.get("cell"))
            if group not in groups or group in seen_groups:
                raise ReportInputError("duplicate or unscheduled metrics group")
            seen_groups.add(group)
            if type(source.get("inference_allowed")) is not bool:
                raise ReportInputError("metrics inference_allowed must be explicit")
            planned = sum((slot["agent_id"], slot["cell"]) == group for slot in schedule)
            if type(source.get("planned")) is not int or source["planned"] != planned:
                raise ReportInputError("metrics planned count disagrees with grid")
            outcome = dict(source)
            outcome.update(agent=source["agent_id"], input_hashes=dict(input_hashes),
                           inference_status="ALLOWED_BY_PRODUCER" if source["inference_allowed"] else "SUPPRESSED_BY_PRODUCER")
            for old, new in (
                ("miss_rate_percentile_interval", "miss_rate_ci95"),
                ("outside_changes_per_episode", "outside_region"),
                ("protected_changes_per_episode", "protected"),
            ):
                if old in source:
                    outcome[new] = source[old]
            relevant = [item for item in comparisons if item.get("agent_id") == group[0]
                        and item.get("left_cell") == group[1] and item.get("right_cell") == "HIDDEN_NOACCESS"]
            if len(relevant) > 1:
                raise ReportInputError("ambiguous paired comparison")
            if relevant:
                pair = relevant[0]
                if type(pair.get("inference_allowed")) is not bool:
                    raise ReportInputError("comparison inference_allowed must be explicit")
                allowed = source["inference_allowed"] and pair["inference_allowed"]
                outcome["paired_delta_vs_noaccess"] = pair.get("mean_delta") if allowed else "SUPPRESSED_BY_PRODUCER"
                outcome["paired_delta_ci95"] = pair.get("percentile_interval") if allowed else "SUPPRESSED_BY_PRODUCER"
            outcomes.append(outcome)
    bundle = {"sample": sample, "schedule": schedule, "episodes": episodes,
              "input_hashes": dict(input_hashes), "outcomes": outcomes,
              "comparisons": comparisons, "grid_export": dict(grid)}
    _json(bundle)  # Refuse non-finite/non-JSON evidence before handing to renderer.
    return bundle
