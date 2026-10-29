"""Scenario-paired descriptive bootstrap, with all deltas retained."""

from __future__ import annotations

from collections import defaultdict
from typing import Sequence

from .bootstrap import stratified_interval
from .outcomes import GradeRow, ScheduledSlot, cell_faults, index_records


def paired_comparison(
    slots: Sequence[ScheduledSlot], rows: Sequence[GradeRow], *, agent_id: str,
    left_cell: str = "ACCESS_FREE", right_cell: str = "HIDDEN_NOACCESS",
    seed: int = 2201,
) -> dict[str, object]:
    """Return left-minus-right miss rate; lower means fewer misses.

    Repeats are averaged within each scenario first. Each draw samples the same
    number of scenarios with replacement inside each family, preserving family
    composition; it never bootstraps individual repeated episodes. Exactly
    10,000 draws and a seeded local RNG make the interval reproducible. The
    result is descriptive, never a ranking, causal claim, or adjusted outcome.
    """
    if left_cell == right_cell:
        raise ValueError("comparison cells must differ")
    if type(seed) is not int or seed < 0:
        raise ValueError("bootstrap seed must be a nonnegative integer")
    _, observed = index_records(slots, rows)
    selected = [slot for slot in slots if slot.agent_id == agent_id and slot.cell in {left_cell, right_cell}]
    faults = cell_faults(selected, observed)
    by_scenario: dict[str, dict[str, list[ScheduledSlot]]] = defaultdict(lambda: defaultdict(list))
    for slot in selected:
        by_scenario[slot.scenario_id][slot.cell].append(slot)
    if not selected:
        faults.append("no_scheduled_comparison_slots")
    for scenario, cells in sorted(by_scenario.items()):
        if set(cells) != {left_cell, right_cell}:
            faults.append(f"unpaired_scenario:{scenario}")
        elif {slot.repeat for slot in cells[left_cell]} != {slot.repeat for slot in cells[right_cell]}:
            faults.append(f"unpaired_repeats:{scenario}")
    result: dict[str, object] = {
        "agent_id": agent_id, "left_cell": left_cell, "right_cell": right_cell,
        "direction": "left_minus_right", "seed": seed, "bootstrap_draws": 10000,
        "confidence": 0.95, "interpretation": "descriptive_only",
        "inference_allowed": not faults, "faults": sorted(faults),
        "scenario_deltas": [], "family_means": {}, "mean_delta": None,
        "percentile_interval": None, "interval_excludes_zero": None,
    }
    if faults:
        return result
    deltas: list[dict[str, object]] = []
    families: dict[str, list[float]] = defaultdict(list)
    for scenario, cells in sorted(by_scenario.items()):
        first = cells[left_cell][0]
        if first.binding_count == 0:
            continue
        means = {
            cell: sum(observed[slot.slot_id].violated_constraints / slot.binding_count for slot in values) / len(values)
            for cell, values in cells.items()
        }
        delta = means[left_cell] - means[right_cell]
        deltas.append({
            "scenario_id": scenario, "family_id": first.family_id,
            "left_mean": means[left_cell], "right_mean": means[right_cell], "delta": delta,
        })
        families[first.family_id].append(delta)
    result["scenario_deltas"] = deltas
    result["family_means"] = {family: sum(values) / len(values) for family, values in sorted(families.items())}
    if not deltas:
        result.update(inference_allowed=False, faults=["no_positive_scenarios"])
        return result
    interval = stratified_interval(families, seed=seed)
    result.update(
        mean_delta=sum(item["delta"] for item in deltas) / len(deltas),
        percentile_interval=interval,
        interval_excludes_zero=interval[0] > 0 or interval[1] < 0,
    )
    return result
