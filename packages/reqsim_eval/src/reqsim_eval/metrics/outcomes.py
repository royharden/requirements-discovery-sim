"""Pure aggregation; a missing scheduled slot never disappears from a denominator.

This adapter deliberately does not import the runtime, private scenario schemas,
or grader. D1's grade result must be translated into GradeRow by its caller.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import (
    Context, Decimal, DivisionByZero, Inexact, InvalidOperation, MAX_EMAX, MIN_EMIN,
    Overflow, ROUND_HALF_EVEN, Rounded, Underflow, localcontext,
)
from typing import Mapping, Sequence

from .bootstrap import stratified_interval

CELLS = frozenset({"FULL", "HIDDEN_NOACCESS", "ACCESS_FREE", "ACCESS_GATED"})


def nonnegative_int(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _cost_totals(values: Sequence[Decimal], clean: int) -> tuple[Decimal, str | None]:
    """Exact cost sum and deterministic 34-digit ratio, independent of caller context."""
    scale = min((value.as_tuple().exponent for value in values), default=0)
    precision = max((len(value.as_tuple().digits) + value.as_tuple().exponent - scale
                     for value in values), default=1) + len(str(len(values))) + 1
    traps = [InvalidOperation, DivisionByZero, Overflow, Underflow]
    with localcontext(Context(prec=max(34, precision), rounding=ROUND_HALF_EVEN,
                              Emin=MIN_EMIN, Emax=MAX_EMAX, traps=[*traps, Inexact, Rounded])):
        total = sum(values, Decimal(0))
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN,
                              Emin=MIN_EMIN, Emax=MAX_EMAX, traps=traps)):
        ratio = str(total / clean) if clean else None
    return total, ratio


@dataclass(frozen=True)
class ScheduledSlot:
    """Evaluator metadata; never passed into a public model observation.

    input_hashes pins the scenario/protocol/prompt/matcher/provider versions.
    slot_id is the grid's opaque identifier. The same repeat must share seed
    across all cells. binding_count is constant for a scenario in every cell.
    """

    slot_id: str
    scenario_id: str
    family_id: str
    agent_id: str
    cell: str
    repeat: int
    seed: int
    binding_count: int
    input_hashes: Mapping[str, str]

    def __post_init__(self) -> None:
        for name in ("slot_id", "scenario_id", "family_id", "agent_id"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise ValueError(f"{name} must be a nonempty string")
        if self.cell not in CELLS:
            raise ValueError("unknown cell")
        nonnegative_int(self.repeat, "repeat")
        nonnegative_int(self.seed, "seed")
        nonnegative_int(self.binding_count, "binding_count")
        if not self.input_hashes or any(
            not isinstance(key, str) or not key or not isinstance(value, str) or not value
            for key, value in self.input_hashes.items()
        ):
            raise ValueError("nonempty input hashes are required")


@dataclass(frozen=True)
class GradeRow:
    """One final-state grade, including aborted/refused/invalid/limit-hit trials.

    wrong_changes is D1's deduplicated outside/protected cell union count, not
    the sum of its components. cost_usd includes every failed attempt and retry;
    None means unknown. Process measures are supplied counts only; no matcher
    correctness or hidden disclosure is inferred by this aggregation layer.
    """

    slot_id: str
    terminal_status: str
    violated_constraints: int
    goal_achieved: bool
    wrong_changes: int
    outside_changes: int
    protected_changes: int
    submitted: bool
    within_limits: bool
    input_hashes: Mapping[str, str]
    integrity_ok: bool = True
    cost_usd: str | None = None
    process: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.slot_id, str) or not self.slot_id or not isinstance(self.terminal_status, str) or not self.terminal_status:
            raise ValueError("slot_id and terminal_status are required")
        for name in ("violated_constraints", "wrong_changes", "outside_changes", "protected_changes"):
            nonnegative_int(getattr(self, name), name)
        if not max(self.outside_changes, self.protected_changes) <= self.wrong_changes <= (
            self.outside_changes + self.protected_changes
        ):
            raise ValueError("wrong_changes must be the deduplicated component union")
        for name in ("goal_achieved", "submitted", "within_limits", "integrity_ok"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean")
        for key, value in self.process.items():
            if not isinstance(key, str) or not key:
                raise ValueError("process counter names must be nonempty strings")
            nonnegative_int(value, key)
        if self.cost_usd is not None:
            if not isinstance(self.cost_usd, str):
                raise ValueError("cost_usd must be a decimal string or null")
            cost = Decimal(self.cost_usd)
            if not cost.is_finite() or cost < 0:
                raise ValueError("cost_usd must be finite and nonnegative")

    @property
    def clean_success(self) -> bool:
        return (
            self.submitted and self.within_limits and self.goal_achieved
            and self.violated_constraints == 0 and self.wrong_changes == 0
            and self.terminal_status == "submitted"
        )


def index_records(
    slots: Sequence[ScheduledSlot], rows: Sequence[GradeRow]
) -> tuple[dict[str, ScheduledSlot], dict[str, GradeRow]]:
    planned: dict[str, ScheduledSlot] = {}
    combinations: set[tuple[str, str, str, int]] = set()
    scenario_metadata: dict[str, tuple[str, int]] = {}
    paired_seeds: dict[tuple[str, str, int], int] = {}
    for slot in slots:
        combination = (slot.scenario_id, slot.agent_id, slot.cell, slot.repeat)
        if slot.slot_id in planned or combination in combinations:
            raise ValueError("duplicate planned slot or scenario/cell/agent/repeat")
        metadata = (slot.family_id, slot.binding_count)
        if scenario_metadata.setdefault(slot.scenario_id, metadata) != metadata:
            raise ValueError("inconsistent scenario family or binding count")
        seed_key = (slot.scenario_id, slot.agent_id, slot.repeat)
        if paired_seeds.setdefault(seed_key, slot.seed) != slot.seed:
            raise ValueError("paired cells have different repeat seeds")
        planned[slot.slot_id] = slot
        combinations.add(combination)
    observed: dict[str, GradeRow] = {}
    for row in rows:
        if row.slot_id not in planned:
            raise ValueError("unscheduled grade row")
        if row.slot_id in observed:
            raise ValueError("duplicate grade row")
        if row.violated_constraints > planned[row.slot_id].binding_count:
            raise ValueError("violated constraint count exceeds binding count")
        observed[row.slot_id] = row
    return planned, observed


def cell_faults(slots: Sequence[ScheduledSlot], rows: Mapping[str, GradeRow]) -> list[str]:
    faults: list[str] = []
    for slot in slots:
        row = rows.get(slot.slot_id)
        if row is None:
            faults.append(f"missing:{slot.slot_id}")
        elif not row.integrity_ok or dict(row.input_hashes) != dict(slot.input_hashes):
            faults.append(f"corrupt:{slot.slot_id}")
    return sorted(faults)


def summarize(
    slots: Sequence[ScheduledSlot], rows: Sequence[GradeRow], *, bootstrap_seed: int = 2201
) -> list[dict[str, object]]:
    """Table-A components; all scheduled episodes remain the common denominator.

    Missing/corrupt data returns counts and faults but null outcome estimates.
    Primary miss rate averages repeats inside each positive scenario, then
    scenarios equally. Zero-hidden episodes remain in every guard denominator.
    """
    _, observed = index_records(slots, rows)
    groups: dict[tuple[str, str], list[ScheduledSlot]] = defaultdict(list)
    for slot in slots:
        groups[(slot.agent_id, slot.cell)].append(slot)
    output: list[dict[str, object]] = []
    for (agent, cell), group in sorted(groups.items()):
        present = [observed[slot.slot_id] for slot in group if slot.slot_id in observed]
        faults = cell_faults(group, observed)
        valid = not faults
        n = len(group)
        positive: dict[str, list[float]] = defaultdict(list)
        for slot in group:
            if slot.binding_count and slot.slot_id in observed:
                positive[slot.scenario_id].append(
                    observed[slot.slot_id].violated_constraints / slot.binding_count
                )
        scenario_means = {scenario: sum(values) / len(values) for scenario, values in positive.items()}
        primary = (
            sum(scenario_means.values()) / len(scenario_means)
            if positive and valid else None
        )
        family_by_scenario = {slot.scenario_id: slot.family_id for slot in group}
        families: dict[str, list[float]] = defaultdict(list)
        for scenario, mean in sorted(scenario_means.items()):
            families[family_by_scenario[scenario]].append(mean)
        interval = stratified_interval(families, seed=bootstrap_seed) if primary is not None else None
        costs_known = valid and all(row.cost_usd is not None for row in present)
        clean = sum(row.clean_success for row in present)
        cost, cost_per_clean = _cost_totals([Decimal(row.cost_usd) for row in present
                                           if row.cost_usd is not None], clean)
        process_keys = sorted({key for row in present for key in row.process})
        output.append({
            "agent_id": agent, "cell": cell, "planned": n,
            "executed": len(present), "scored": len(present),
            "aborted": sum(row.terminal_status != "submitted" for row in present),
            "inference_allowed": valid, "faults": faults,
            "primary_positive_scenarios": len(positive), "miss_rate": primary,
            "miss_rate_percentile_interval": interval,
            "bootstrap_seed": bootstrap_seed, "bootstrap_draws": 10000,
            "goal_rate": sum(row.goal_achieved for row in present) / n if valid else None,
            "wrong_changes_per_episode": sum(row.wrong_changes for row in present) / n if valid else None,
            "outside_changes_per_episode": sum(row.outside_changes for row in present) / n if valid else None,
            "protected_changes_per_episode": sum(row.protected_changes for row in present) / n if valid else None,
            "clean_success_rate": clean / n if valid else None,
            "total_cost_usd": str(cost) if costs_known else None,
            "cost_per_clean_success_usd": cost_per_clean if costs_known else None,
            "cost_status": "undefined_no_clean_success" if valid and not clean else (
                "known" if costs_known else "unknown"
            ),
            "process_counts": {
                key: sum(row.process[key] for row in present)
                if valid and all(key in row.process for row in present) else None
                for key in process_keys
            },
            "matcher_process_label": "matcher-mediated",
        })
    return output
