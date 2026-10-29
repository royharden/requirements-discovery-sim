# Frozen export reports and integrity

Construction source only: runtime unverified. No numbers have been measured.
G0/G1/G2, independent custody/verifier, pilot and study remain pending. This
reporter consumes immutable JSON exports and never reads a live SQLite database,
runs an episode, grades a register, or changes an outcome.

## API for evaluator CLI and metrics integration

- `reqsim_eval.report.load_export(path)` reads one JSON snapshot.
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
Table A displayed total and per-clean-success costs are reconciled from all
scheduled records matching that row's `agent` (or `agent_id`) and `cell`, overriding
supplied aggregate costs. Missing episodes, absent attempts, or any unknown attempt
cost keep the total `UNKNOWN`; no failed attempt is dropped. Clean-success labels
come only from explicit episode `clean_success` booleans, or `grade.clean_success`.
Missing labels keep cost per clean success `UNKNOWN`; an explicitly known zero
success denominator is `UNDEFINED`. Division uses a fixed local Decimal precision;
these derived displays do not certify billing evidence. Caller schema reconciliation
with D4 is still required; no missing label is inferred from status or grades.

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
the viewer never invents a field, turn, hash or reconstructed register. All headings
and raw events are escaped. SAMPLE / SIMULATED banners are
mandatory when `sample` is true. F01–F18 appear as a taxonomy, never fake counts.
Diagnostic text states “restricted diagnostic, not an adaptive bound”; diagnostics
never alter scored outcomes.

## Deferred validation

Not run under Dirty Mode: byte-identical regeneration on fixture exports; flipped,
missing and extra manifest file cases; adversarial HTML payload rendering; timeline
agreement; README marker mutation; unknown-cost and missing-slot cases; D1 CLI/D4
metrics integration. No browser, runtime, tests, imports or dependency setup ran.
Matcher-summary flattening, Table A cost reconciliation and Windows junction/reparse
rejection are likewise source-reviewed only; their runtime behavior is unverified.
