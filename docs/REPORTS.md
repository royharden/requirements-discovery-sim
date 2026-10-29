# Frozen export reports and integrity

Focused local NORMAL-mode tests now exercise deterministic report regeneration,
escaping, Decimal-context independence, failed-attempt and unknown costs,
missing slots, a real grid adapter, joined controller/broker output and integrity
missing/extra/flipped controls. No held-out or agent study numbers are asserted.
G0/G1/G2, independent custody/verifier, pilot and study remain pending. This
reporter consumes immutable JSON exports and never reads a live SQLite database,
runs an episode, grades a register, or changes an outcome.

## API for evaluator CLI and metrics integration

- `reqsim_eval.report.load_export(path)` reads one JSON snapshot.
- `grid_report_bundle(grid, *, sample, input_hashes, metrics=None, attempts=None)`
  explicitly converts the frozen D4 `run_grid` export and optional `aggregate`
  export to a render bundle. This trusted evaluator adapter never imports runtime
  packages or executes metrics, episodes, or ledger methods.
- `render_reports(bundle) -> ReportArtifacts` returns deterministic `jsonl`,
  `markdown`, and static `html` strings without writing files.
- `write_reports(artifacts, output_dir)` writes a **new** directory containing
  `results.jsonl`, `results.md`, and `index.html`; it refuses an existing directory.
- `check_readme_numbers(readme, expected)` checks explicit
  `<!-- reqsim-number:NAME=VALUE -->` markers, reporting missing/duplicate/unknown
  markers and mismatches. It does not certify arbitrary prose numbers.
- `reqsim_eval.integrity.build_manifest(root, manifest_name="MANIFEST.sha256")`
  hashes all regular files except the one manifest path.
- `manifest_json(manifest)` serializes the versioned JSON manifest;
  `load_manifest(path)` rejects malformed/duplicate-key input.
- `verify_manifest(root, manifest, manifest_name="MANIFEST.sha256")` returns
  `IntegrityResult(ok, issues, checked_files)` via `.ok` property. Issue codes are
  `MISSING_FILE`, `EXTRA_FILE`, and `HASH_MISMATCH`; malformed paths, symlinks,
  junctions/reparse entries or resolved entries outside the bundle root,
  unsupported files and malformed manifests raise `ManifestError`.

The integrity manifest format is JSON, even though its conventional filename is
`MANIFEST.sha256`: `{"version":"reqsim-sha256-v1","files":{"relative/path":"64 lowercase hex"}}`.
Paths are relative POSIX names, without backslashes, drive prefixes, dot segments,
control characters, or case-ambiguous duplicates. No broad ignore list exists.
Verification checks bytes only and never supplies custody/admission acceptance.
Callers must freeze inputs before hashing and retain that immutable snapshot;
concurrent mutation cannot be made trustworthy by a report generator.

## Provisional JSON bundle contract

`render_reports` requires an object with `sample` (explicit boolean), `schedule`
(all scheduled slots), and `episodes` (recorded episodes, possibly empty).
Every schedule/episode row has a unique nonempty `slot_id` (or `trial_id` fallback).
Unscheduled results and duplicate IDs reject the bundle. Missing episodes stay in
JSONL and the failure table and suppress inference for their affected cells.

Episode rows contain `status`, `attempts` (each with globally unique `attempt_id` and
`cost_usd` Decimal string or null/`UNKNOWN`), `events` in logical recorded order,
and `failures` (`code`, `detail`). Schedule rows carry `scenario_id`, `agent`,
`cell`, repeat and producer metadata as available. Every original schedule and
episode object is retained in JSONL. Failed attempts count toward the displayed
cost; no attempts or any unknown attempt cost makes total cost unknown.

Optional bundle fields: `input_hashes` (name to lowercase SHA256), `outcomes`
(D4's precomputed Table A rows), `matcher` (flat Table B rows, an
`evaluate_questions` summary mapping, or a list containing such summaries),
`diagnostics` (Table C rows). Summary `overall` and each `by_category` aggregate
become separate rows. Nested rates map to the table's rate column names and retain
their numerator, denominator, value and status in `rate_evidence`; raw TP/FP/FN,
selected/gold counts, gold-empty counts and abstentions stay visible. A zero
denominator displays `UNDEFINED`, never zero or an apparent floor pass. Inconsistent
rate counts/status/value reject the bundle. Missing metric cells display
`NOT_MEASURED`; null displays `UNKNOWN`.
The renderer never invents confidence intervals, success rates, zero costs or
paired effects. D4 owns metrics and inference. Table A rows sort reference agents
first; stable identifiers and canonical JSON determine all remaining ordering.
SAMPLE outputs are always descriptive: every rendered outcome has
`inference_allowed=false` and `SAMPLE_DESCRIPTIVE_ONLY`, with paired deltas and
intervals suppressed; comparisons also have false inference permission and no
paired effect/interval. Missing-slot suppression remains visible where applicable.
Each SAMPLE JSONL record carries `interpretation=descriptive_only` and
`admission=PENDING`. A producer's grid-completeness flag can remain inside raw
`grid_provenance` as historical input evidence; it never authorizes study inference.
Non-SAMPLE records explicitly carry `admission=NOT_ASSESSED_BY_REPORTER`: producer
assertions are not G0/G1/G2 admission. No renderer path decides those gates.
For either SAMPLE or non-SAMPLE exports, an outcome affected by a missing slot
or a pending/started/unscored grid record always has `inference_allowed=false`
alongside `SUPPRESSED_MISSING_SLOT` and suppressed paired effects/intervals.
This includes comparisons requiring an incomplete HIDDEN_NOACCESS cell. Complete
non-SAMPLE producer assertions remain unchanged. Raw provenance is retained.
Table A displayed total and per-clean-success costs are reconciled from all
scheduled records matching that row's `agent` (or `agent_id`) and `cell`, overriding
supplied aggregate costs. Missing episodes, absent attempts, or any unknown attempt
cost keep the total `UNKNOWN`; no failed attempt is dropped. Clean-success labels
come only from explicit episode `clean_success` booleans, or `grade.clean_success`.
Missing labels keep cost per clean success `UNKNOWN`; an explicitly known zero
success denominator is `UNDEFINED`.

Cost parsing and arithmetic use fresh, fully specified Decimal contexts, never
the caller's ambient precision, rounding, flags or traps. Decimal strings parse
exactly without quantization, including valid exponent/scale forms. Attempt and
Table A totals use enough precision to align every input scale plus carry digits;
both Inexact and Rounded are trapped, so a total is never silently rounded.
Derived cost per clean success uses 34 significant digits and `ROUND_HALF_EVEN`,
including repeating quotients such as a total of 1 divided by three successes.
Both contexts explicitly set `Emin=decimal.MIN_EMIN`, `Emax=decimal.MAX_EMAX`
(the implementation's full supported range), `capitals=1`, `clamp=0`, and empty
flags. InvalidOperation, DivisionByZero, Overflow and Underflow are always
trapped; all other traps are disabled except the exact-total rounding traps.
An unrepresentable operation fails with `ReportInputError`, never a zero fallback.
The exact total remains visible even when its derived quotient is rounded.
These derived displays do not certify billing evidence. No missing clean-success
label is inferred from a completed grid status or an aggregate success rate.

## D4 source mapping (provisional; focused local adapter validation)

The reconciled producers are `reqsim.runner.grid.Slot`, `run_grid`, and
`reqsim_eval.runner.metrics.aggregate`. Supply immutable JSON mappings, never
dataclass objects, live SQLite handles, or paths inferred from the current directory.
`load_export` reads one explicit JSON file; the adapter does not discover resources.

| Producer | Report consumer |
| --- | --- |
| `Slot.slot_id/trial_id/scenario_id/cell/agent_id/repeat/seed` | Same keys in each `schedule` row; all seven required |
| `run_grid.format == reqsim-grid-v1`, `rows`, `planned` | Every row retained; `planned` must equal row count |
| Row `status=pending` | Schedule only; explicit `MISSING` episode in rendered JSONL, missing-slot failure |
| Row `status=started/unscored` | Retained unscored episode, raw `grid_record`, ambiguity/failure status; no invented grade |
| Row `status=completed`, `result` | Result mapping becomes episode; status comes from result, never from grid completion; raw `grid_result` retained |
| Grid hashes/status/ambiguity metadata | Preserved as `grid_provenance` in each JSONL record; schedule labels stay trusted-only |
| Explicit input pin mapping | `input_hashes`; lowercase SHA256 values required by renderer; never inferred from absent rows |
| `aggregate.schema == reqsim-metrics-provisional-v1`, `outcomes` | Table A rows; `agent_id` also mapped to display `agent` |
| `miss_rate_percentile_interval` | `miss_rate_ci95` without recomputation |
| `outside_changes_per_episode` / `protected_changes_per_episode` | `outside_region` / `protected` |
| `process_counts` | Raw supplied counts displayed as counts, never silently converted to rates |
| `inference_allowed`, `faults` | Explicit producer disposition and faults retained; false suppresses paired effects |
| `comparisons` | Every H1/H2/gap comparison retained and displayed with its original left/right cells and left-minus-right direction |
| Comparison ACCESS_FREE vs HIDDEN_NOACCESS | Table A's delta and interval on the ACCESS_FREE row only when both producer inference flags allow it |

All other Table A measures use identically named producer fields. Absent process
rates remain NOT_MEASURED. The reporter does not create intervals or additional
comparisons. Missing/pending/started/unscored slots suppress supplied paired
effects for affected cells, even if a producer mistakenly supplies a value.
Scored aborted episodes remain eligible for the producer's failure denominators;
they are never dropped merely because they did not submit. Missing grade or
integrity faults remain D4's explicit inference refusal, not a successful episode.

`attempts`, if supplied separately, is a frozen flat list of objects containing
`trial_id`, globally unique `attempt_id`, and `cost_usd` (Decimal string or null).
Join is exact trial ID to Slot.trial_id; unscheduled/duplicate attempts reject.
Retain every started/failed/retried attempt, not just final settlements. The
ledger's caller must explicitly join `planned.trial_id` from each started record
to its terminal record; an unmatched started record has unknown cost. The adapter
does not read a live journal, infer nondispatch, or price usage. Record-only ledger
settlements have null costs, even with usage: UNKNOWN remains UNKNOWN.
Embedded `result.attempts` is an alternative to separate `attempts`; providing both
rejects ambiguity. Explicit attempt evidence for a pending slot rejects the
inconsistent campaign instead of silently discarding evidence.

`result.clean_success` (or `result.grade.clean_success`) must be an explicit
boolean supplied by trusted composition. `GradeRow.clean_success` is a property,
not part of `dataclasses.asdict(GradeRow)`; a composition caller exporting that
row must explicitly add the property to its episode export. Never derive it from
`aggregate.clean_success_rate`. Missing success labels keep cost/success UNKNOWN.
D1 publishes the grade mapping; D4 owns trusted grade-to-GradeRow translation,
ScheduledSlot enrichment and metrics/attempt export production;
D3's adapter consumes their frozen JSON and retains unknowns. D2 owns runtime
composition and cannot import this evaluator adapter. Full integration is deferred.

Contract input: integrated D1 `docs/CONTRACTS.md` at
`816497b4bdc48de271e2134efbf757d60661ac5e` (INTEGRATION-R3). Grid Slot does
not contain evaluator family_id/binding_count/input_hashes; D4 adds these only
when constructing ScheduledSlot. Report schedules retain the original grid fields
and explicit input pins. Missing grades stay missing; actual aborted episodes may
be graded without becoming clean successes. The D1 report CLI consumes the
render bundle, not raw metrics: trusted composition first calls
`grid_report_bundle`, freezes that result as explicit JSON, then supplies it to
`load_export -> render_reports -> write_reports`. No automatic grading or path
discovery is implied by the report CLI.

Table A fields: agent, cell, planned, executed, scored, aborted, miss_rate,
miss_rate_ci95, paired_delta_vs_noaccess, paired_delta_ci95, goal_rate,
wrong_changes_per_episode, outside_region, protected, clean_success_rate,
pre_edit_disclosure, asks_per_episode, lexicon_denials, unlocking_empty_asks,
limit_hits, cost_per_clean_success_usd, total_usd, input_hashes, inference_status. Optional `reference`
boolean controls reference-first ordering. Matcher row names are documented in
the source `_B_COLUMNS`; diagnostic rows use diagnostic/label/result.
The renderer suppresses supplied paired-delta values for every cell with a missing
scheduled slot, and all deltas versus NOACCESS if that reference cell is incomplete;
full D4 inference eligibility remains the metrics producer's job. Non-success
terminal statuses are shown in the failure list even if no detailed failure rows
were exported; substantive goal/constraint failure classification comes from the
evaluator, not this renderer.

HTML includes no scripts or external assets. Every input-derived text passes
through HTML escaping, including event JSON, headings, IDs and table values.
Markdown input text also escapes link/image, emphasis, code, heading and list
punctuation before HTML escaping; producer text cannot activate remote images.
Only renderer-owned table syntax and line-break tags remain active markup.
The replay viewer shows the complete recorded event object, preserving per-field
before/after changes if provided by the producer. Replay headings show the recorded
requirement_id/clause from the event, `event.arguments`, or `event.action.arguments`,
plus logical turn (`logical_turn` or `turn`) and state hash (`state_hash`,
`state_hash_after`, or `canonical_state_hash`). Unknown fields display `UNKNOWN`;
The D2 world event envelope `{kind, payload, state_hash, ...}` is also read:
payload.requirement_id/clause and payload.turn supply headings when present;
payload.tool or kind supplies the tool label. Edit events without a recorded turn
keep UNKNOWN rather than inheriting an earlier event's turn.
the viewer never invents a field, turn, hash or reconstructed register. All headings
and raw events are escaped. SAMPLE / SIMULATED banners are
mandatory when `sample` is true. F01–F18 appear as a taxonomy, never fake counts.
An episode explicitly marked `sample=true` cannot be exported with `sample=false`.
Diagnostic text states “restricted diagnostic, not an adaptive bound”; diagnostics
never alter scored outcomes.

## Deferred validation

Not run under Dirty Mode: byte-identical regeneration on fixture exports; flipped,
missing and extra manifest file cases; adversarial HTML payload rendering; timeline
agreement; README marker mutation; unknown-cost and missing-slot cases; D1 CLI/D4
metrics integration. No browser, runtime, tests, imports or dependency setup ran.
Matcher-summary flattening, Table A cost reconciliation and Windows junction/reparse
rejection are likewise source-reviewed only; their runtime behavior is unverified.
