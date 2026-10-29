# Provisional evaluator metrics interchange

Construction source only; runtime unverified. This consumer adapter reconciles
provisional D1/D2/D3 source shapes, not a replacement scenario schema. It reads final
grader exports and frozen schedule metadata, never private scenario text, gold
questions or reference solutions. Runtime code must never import this package.

`ScheduledSlot` fields: `slot_id`, `scenario_id`, `family_id`, `agent_id`, `cell`,
`repeat`, `seed`, `binding_count`, `input_hashes`. Cells are FULL,
HIDDEN_NOACCESS, ACCESS_FREE and ACCESS_GATED. Input hashes must identify all
frozen inputs. Scenario metadata and repeat seeds must agree across cells.

`GradeRow` fields: `slot_id`, `terminal_status`, `violated_constraints`,
`goal_achieved`, `wrong_changes`, `outside_changes`, `protected_changes`,
`submitted`, `within_limits`, `input_hashes`; optional `integrity_ok` (true),
`cost_usd` (null), `process` (empty mapping). `wrong_changes` is the deduplicated
union of outside-region and protected changed cells, supplied by D1. A submitted
terminal status is spelled `submitted`; every other status is an aborted outcome.
Abort, refusal, invalid output and limit-hit rows still need their final register
graded. `executed` counts supplied terminal grade rows, not provider attempts;
ungraded started slots are missing and remain in `planned` and in the fault list.
Provider attempt counts and intermediate progress belong to the runtime grid.

Cost is a nonnegative Decimal string including all attempts, or null. Any unknown
episode cost keeps total and cost-per-clean-success unknown. Zero clean successes
produce an undefined cost-per-success, never a division or invented zero.
Process counters are caller-supplied nonnegative integers; omitted counters are
unknown, not implicitly zero. Provide explicit zeros for known absent events.
Disclosure/ask counts remain labelled matcher-mediated.

APIs: `summarize(slots, rows, bootstrap_seed=2201)` yields Table A components;
`paired_comparison(..., agent_id=..., left_cell=..., right_cell=..., seed=2201)`
yields a left-minus-right primary miss-rate difference. Repeats average within
scenario first. Positive scenarios receive equal weight, preserving family sample
sizes in a seeded 10,000-draw percentile bootstrap. Every scenario delta and
family mean is returned; intervals spanning zero imply no ranking. Zero-hidden
scenarios are excluded only from primary miss means, and remain in guard and
clean-success denominators. Missing/corrupt records suppress affected-cell
inference, including pairs; rows are never selectively dropped. Samples and study
admission status are not inferred from statistics.

All metric entry points, including `aggregate` and the CLI's `--bootstrap-seed`,
default to the preregistered seed 2201.

`reqsim_eval.runner.metrics.aggregate({"slots": [...], "grades": [...]})`
constructs these records from JSON mappings and returns summary plus H1, H2 and
NOACCESS-minus-FULL gap comparisons. D1 may lazily dispatch its CLI to
`reqsim_eval.runner.metrics.metrics_main(argv)`. Gap-closed shares and beneficial
claims are deliberately not calculated: they require the gap interval excluding
zero, separate guard comparisons and an approved preregistered cost threshold.

## Explicit trusted adapters

`reqsim_eval.runner.adapters.scheduled_slots(manifest, scenario_metadata=...,
input_hashes=...)` consumes the actual grid `schedule.json` object. Grid Slot
fields are `slot_id, trial_id, scenario_id, cell, agent_id, repeat, seed`.
The adapter drops only redundant `trial_id` after checking equality and adds
trusted `scenario_metadata[scenario_id] = {family_id, binding_count}` plus the
explicit pins (which must equal manifest `input_pins`). It never filters the
schedule by journal completion. Family and binding data stay evaluator-only.

`grade_row(slot, grade, terminal_status=..., submitted=..., within_limits=...,
input_hashes=..., integrity_ok=..., cost_usd=None, process=None)` consumes D1's
actual `reqgrade.grader.grade` mapping:

| D1 result | GradeRow field |
| --- | --- |
| scenario_id, binding_constraint_count | checked against slot metadata |
| len(violated_binding_constraints), checked against misses | violated_constraints |
| goal_achieved | goal_achieved |
| len(wrong_changes), checked against wrong_change_count | wrong_changes |
| len(outside_region) | outside_changes |
| len(protected_changes) | protected_changes |

Cell reference lists must be unique and wrong_changes must exactly equal the
outside/protected union. D2 must explicitly supply status/submit/limits evidence;
`state_satisfied` alone is never clean success. Aborted final registers still get
graded. Missing finals get no GradeRow; they suppress inference and keep their
scheduled denominator. Hash mismatch/integrity failures remain faults.

`grid_episodes(slots, run_grid_result)` validates every grid row against the
frozen schedule. Completed rows unwrap D2's `result`, retaining controller status,
final register/events and `runner_receipt`; nested attempt receipts become D3's
top-level `attempts`. Pending slots remain absent episodes. Started/unscored rows
retain grid status/error records with no invented final state, attempts or grade.
Every scheduled row must be present in the grid result, including pending rows.
No runtime import or grading occurs in this adapter.

`report_bundle(slots, grades, episodes=..., input_hashes=..., sample=...)` returns
D3 `render_reports`' actual required `schedule`, `episodes`, `sample` and optional
`input_hashes`, `outcomes`. It validates episode/grade identity and terminal status,
derives clean_success only from valid GradeRows, and retains missing grades.
The Table A mapping is agent_id -> agent, miss_rate_percentile_interval ->
miss_rate_ci95, outside_changes_per_episode -> outside_region,
protected_changes_per_episode -> protected, total_cost_usd -> total_usd; hashes
and inference_status are explicit. H1 supplies ACCESS_FREE's paired delta vs
NOACCESS. Other comparisons, scenario deltas and family means remain in the
bundle's `comparisons` field, with their actual direction; they are never relabelled
as a different comparison. D3's reconciled provisional renderer retains complete
comparisons (including scenario deltas and family means) in JSONL and renders
their summary intervals in Markdown/HTML.
Unknown process rates remain NOT_MEASURED; raw supplied counts remain attached.

D3 recomputes report costs from ALL episode attempt rows. A missing attempt cost
or empty attempt list remains unknown; a GradeRow total cannot override that.
Model replay receipts currently carry unknown costs, not zero billing evidence.
Do not populate attempt costs from an aggregate. D3 renders every scheduled slot;
its current label distinguishes missing episodes from present unscored episodes,
while the metrics adapter suppresses estimates for both when grades are absent.
These mappings were inspected against provisional unaccepted sibling source;
they still need integrated runtime validation and final contract freeze.

Deferred: runtime hand-computed matrices, seeded bootstrap reproducibility,
incomplete-grid/resume scenarios, invalid input cases, integrated D1/D2/D3 adapters,
all held-out/study admission, independent custody/verifier gates. No values here
are measured research results.
