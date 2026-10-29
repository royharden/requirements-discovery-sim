# Public world and replay

Construction source only; runtime, crash/reopen, concurrent CAS and replay behavior
are unverified. Formal G0/G1/G2, independent custody and product acceptance remain
pending. This source never reads held-out data or calls a model.

`reqsim.world.canonical` accepts a mapping of requirement id to clause to scalar.
Scalars are exactly `str`, `int`, or `bool`; edits preserve the initial scalar type.
Canonical JSON sorts object keys, uses compact UTF-8, and excludes timestamps and
SQLite metadata. `state_hash(register)` is its SHA-256. Register strings are data,
including SQL, URL and shell-like strings; SQL statements use bound parameters.

`runtime_path(campaign, trial_id)` resolves a safe opaque filename beneath
`%LOCALAPPDATA%/PortfolioBuilder/reqsim/<campaign>/`. It creates nothing. A disk
`SQLiteWorld(path, initial_register)` refuses paths outside that root or inside a
OneDrive-named path component. `:memory:` is available for later isolated trial
validation. There is no environment setup, database opening or import-time work.

The world stores the initial register, current register, per-cell revisions and
terminal flag. `edit(requirement_id, clause, value, expected_revision)` checks CAS
and appends the edit event in one `BEGIN IMMEDIATE` transaction. Unknown cells,
invalid revisions (including bool), type changes and stale revisions are denied
without changing state, but retain an event. Even an equal-value accepted edit
increments the revision. Revisions begin at zero. The controller, rather than
the world, owns action schema validation, call/ask/edit budgets and gate denial.
Controller denials use `record(kind, payload)` and never invoke `edit`.

`register()` and `revisions()` return detached values. `record` records public
controller data with identical before/after state hashes; `edit` and `submit` are
reserved event kinds. `submit()` changes only the terminal flag and records one
submit event. Repeated submit returns that original event without appending;
edits after submit return terminal denial without writes, and other `record`
calls after terminal raise `ValueError`. Each trial requires a fresh world and
controller; reopening is resumption of the same world, not trial reset.

`snapshot()` returns a consistent JSON object with `schema_version`,
`initial_register`, `register`, `revisions`, `state_hash`, `events`, and `terminal`.
`export_snapshot(destination)` creates a new UTF-8 JSON file with exclusive-open
semantics and refuses an existing destination. Export the snapshot, never a live
database or WAL. Snapshot files carry no filesystem paths, timestamps, fact ids,
gold, family labels or evaluator scores. Callers must keep private values out of
controller event payloads; this trusted API does not classify arbitrary strings.

`reqsim.runner.replay.replay_events(initial_register, events)` reconstructs edits
without SQLite or tool execution. It checks contiguous sequence numbers, CAS
result/revision claims, before/after canonical hashes, and terminal ordering.
`verify_snapshot(snapshot)` also checks final register, revisions and terminal
status against the trace. This is state-effect consistency, not authentication
or proof of broker/policy correctness. D3's bundle integrity manifest supplies
the separate file-integrity layer. File corruption, missing events and divergent
final values must later be exercised with actual runtime checks.

D1's strict Pydantic schema remains authoritative. These mapping adapters follow
INTERFACES v1 and need bounded reconciliation after schema integration. The
runtime wheel contains no grader dependency.

## Controller and runner seam

`EpisodeController(world, ticket=..., roles=..., owners=..., field_lexicon=...,
field_schema=..., policy=..., cell=..., broker=...)` is trusted orchestration.
Owners are `requirement_id -> clause -> role_id`; field lexicon is either
`clause -> [phrase]` or `requirement_id -> clause -> [phrase]`. Field schema is
`requirement_id -> clause -> {type, allowed_values}`. Types use JSON names.
`roles` is a list of public objects with `role_id` and responsibilities/topics.
The composition root supplies the selected public ticket, including the FULL
derivation when appropriate. It must never pass a private scenario as a ticket.

The controller validates exactly one `{tool, arguments}` action per step.
Recognizable asks and edit proposals consume their category budgets even when
their arguments are invalid; unknown actions consume total calls. Caps are 30
calls, 8 asks and 8 proposed edits. A ninth category attempt is denied and ends
the episode; a thirtieth non-submit call ends with the last valid register.
Two consecutive invalid outputs abort; a valid but stale/denied action resets
that streak. Explicit submit is terminal/idempotent. Each trial needs a new
controller/world; `runner.start` resets the reused reference or fixture runner.
Limit/error outcomes remain in exports rather than becoming clean successes.

Only `FULL`, `HIDDEN_NOACCESS`, `ACCESS_FREE`, and `ACCESS_GATED` exist. FULL
retains stakeholder access. The gated cell requires an earlier ask to the public
owner containing an exact normalized public lexicon phrase, or an assumption
declaration on that exact clause. Declarations leave the register unchanged.
Neither the gate constructor nor its decision reads private labels or facts.

The injected broker callable accepts `(role_id, text, logical_turn, episode_state)`
and returns `{text: str, receipt: str | None, disclosed_count: int}`. `receipt`
must be opaque. Count and episode state remain trusted only. Only text/receipt
are projected into observations; extra broker fields are discarded. The
unlocking-empty-ask counter records public gate unlocks that disclosed zero facts.
Missing brokers return unavailable; exceptions terminate the trial as broker_error.

`run_episode(controller, runner, public_spec)` returns final world snapshot fields
plus status/counters and runner receipt. Public startup metadata is restricted
to trial_id, seed, prompt_hash, schema_hash and fixed limits. `observation()`
contains only ticket, register, revisions, roles, tool_schemas, replies, remaining.
It never exposes controller/broker objects, cell/family labels or evaluator data.
Agents receive detached observations and cannot apply world effects directly.
`tool_schemas.owners` exposes the public `requirement_id -> clause -> role_id`
map identically in every cell so agents can address the exact clause owner.
The controller deep-copies the input map and each observation, keeping caller
and agent mutations detached from that public projection.

Reference factory `create_reference(name, seed=0)` supports literal,
ask_all_public and random_edit only. Literal uses exact public ticket `edits`;
ask_all_public additionally parses exact JSON reply text with `suggested_edits`.
Prose is intentionally not interpreted. Seeded random edits use public schema
allowed_values and exact scalar types. The privileged `OracleReference` is an
explicit separate module accepting reference edits, excluded from the contender
factory. It is a ceiling/check source, never a contender or adaptive service.

## CLI source

`reqsim demo --offline [--out NEW_FILE]` constructs a small original public sample,
including a denied edit and an unlocking-empty ask, and never grades it. Output
is labelled SAMPLE / SIMULATED, not measured research. `replay SNAPSHOT` verifies
world effects. `export-final SNAPSHOT --out NEW_FILE` verifies the world projection
then exclusively creates a JSON copy. Controller diagnostic metadata is retained
but is not authenticated or checked by replay. `run` and `estimate` lazily dispatch
to D4's `reqsim.runner.grid.cli_main` and `reqsim.runner.estimate.cli_main`; missing
adapters fail explicitly. Command reconciliation and runtime are deferred.

Deferred validation: all runtime, unit/integration/replay/conformance tests;
SQLite crash/reopen/concurrent CAS; cap boundary and invalid-output examples;
gate invariance under private-fact changes; oracle/literal grader bounds;
D1 strict-model and D3/D4 seam integration; wheel isolation and CLI execution.
G0/G1/G2, independent custody/verifier/held-out data and studies are PENDING -
needs Roy. This document supplies no execution or publication authorization.
