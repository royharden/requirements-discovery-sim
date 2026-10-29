# Provisional evaluator metrics interchange

Construction source only; runtime unverified. This is a consumer adapter awaiting
D1/D2 contract reconciliation, not a replacement scenario schema. It reads final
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

Deferred: runtime hand-computed matrices, seeded bootstrap reproducibility,
incomplete-grid/resume scenarios, invalid input cases, final D1/D2 adapter,
all held-out/study admission, independent custody/verifier gates. No values here
are measured research results.
