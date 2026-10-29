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

`report_bundle(slots, grades, grid_result=..., input_hashes=..., sample=...,
attempts=None, bootstrap_seed=2201)` composes metrics with D3's authoritative
`reqsim_eval.report.grid_report_bundle`. It passes the ACTUAL full run_grid result,
never a reconstructed subset of completed episodes. D3 owns schedule/status,
attempt and Table A column mappings; this helper checks grid/metrics schedule
identity and supplies clean_success from valid GradeRows only. Missing/corrupt
grades keep success unknown and their estimates suppressed. Nested legacy
`grade.clean_success` cannot override that unknown state. Explicit recorded
attempt exports use D3's flat trial_id/attempt_id/cost_usd schema; omission is
unknown cost, never an inferred zero. Embedded result.attempts is the alternative,
not a second simultaneous source. No model runner_receipt is silently priced.

D3 maps agent_id -> agent, miss_rate_percentile_interval -> miss_rate_ci95,
outside_changes_per_episode -> outside_region and protected_changes_per_episode
-> protected. H1 supplies ACCESS_FREE's paired delta vs NOACCESS. Other
comparisons retain their actual direction. Complete comparisons (including
scenario deltas and family means) remain in JSONL, with summary intervals in
Markdown/HTML. Unknown process rates remain NOT_MEASURED; supplied counts remain
attached. D4 does not duplicate those report calculations or mappings.

D3 recomputes report costs from ALL episode attempt rows. A missing attempt cost
or empty attempt list remains unknown; a GradeRow total cannot override that.
Model replay receipts currently carry unknown costs, not zero billing evidence.
Do not populate attempt costs from an aggregate. D3 renders every scheduled slot;
its current label distinguishes missing episodes from present unscored episodes,
while the metrics adapter suppresses estimates for both when grades are absent.
Input revision: integrated D1/D2/D3 master cbb56097588ff4f3e9d71c2a3bfd29316c66a51d
(INTEGRATION-R4). These source mappings still need integrated runtime validation
and final contract freeze.

Deferred: runtime hand-computed matrices, seeded bootstrap reproducibility,
incomplete-grid/resume scenarios, invalid input cases, integrated D1/D2/D3 adapters,
all held-out/study admission, independent custody/verifier gates. No values here
are measured research results.
