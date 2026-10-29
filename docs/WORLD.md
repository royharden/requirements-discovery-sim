# Public world and replay

Local NORMAL validation covers world CAS, two-connection stale edits,
rollback/crash/reopen, terminal idempotence, replay corruption controls, controller
caps and public observations, offline CLI and authored dev reference diagnostics.
See `tests/d2/` and the pinned D2 NORMAL READY receipt for executed counts/candidate.
Formal G0/G1/G2, independent custody and product acceptance remain pending. This
source never reads held-out data or calls a live model.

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
final values have negative controls in `tests/d2/test_world.py`.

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
plus status/counters and runner receipt. Reference/fixture startup metadata uses
trial_id, seed, prompt_hash, schema_hash and fixed limits. `ModelRunnerAdapter`
instead selects D4's trial_id/seed/prompt_hash/schema_hash/model/max_steps grammar;
`limits` is never passed to `ModelRunner.start`. `observation()` contains only
ticket, register, revisions, roles, policy, fields, tool_schemas, replies, remaining.
It never exposes controller/broker objects, cell/family labels or evaluator data.
Agents receive detached observations and cannot apply world effects directly.
`tool_schemas.owners` exposes the public `requirement_id -> clause -> role_id`
map identically in every cell so agents can address the exact clause owner.
The controller deep-copies the input map and each observation, keeping caller
and agent mutations detached from that public projection.

Reference factory `create_reference(name, seed=0)` supports literal,
ask_all_public and random_edit only. Literal uses exact public ticket `edits`;
ask_all_public additionally parses exact JSON reply text with `suggested_edits`.
Prose is intentionally not interpreted. Role questions retain D1's singular
responsibility, with legacy topics/responsibilities taking precedence. Seeded
random edits use explicit public allowed_values/enum when supplied, including an
explicit empty domain (no fallback). For D1 type-only fields they derive small
alternatives from the current public scalar: bool flip, integers +/-1 within
signed 32-bit bounds (zero for an out-of-range current value), strings toggling
between `edited` and empty. Exact declared scalar type and CAS revision still
apply. These are type-legal proposals, with no assertion of hidden correctness.
The privileged `OracleReference` is an
explicit separate module accepting reference edits, excluded from the contender
factory. It is a ceiling/check source, never a contender or adaptive service.

## CLI source

`reqsim demo --offline [--out NEW_FILE]` constructs a small original public sample,
including a denied edit and an unlocking-empty ask, and never grades it. Output
is labelled SAMPLE / SIMULATED, not measured research. `replay SNAPSHOT` verifies
world effects. `export-final SNAPSHOT --out NEW_FILE` verifies the world projection
then exclusively creates a JSON copy. Controller diagnostic metadata is retained
but is not authenticated or checked by replay. D2 owns option parsing for `run`
and `estimate`; these commands lazily call the actual D4 `make_schedule`,
`run_grid`, `Price` and `estimate` functions. There are no cli_main assumptions.

`reqsim estimate --input EXPLICIT_JSON` accepts a closed object containing
`episodes_by_model` (model to positive count), `prices` (model to
`{input_per_million: decimal-string, output_per_million: decimal-string,
dated_snapshot: string}`), `max_input_tokens`, `max_output_tokens`, and optional
`steps`/`nondispatch_retries`. Missing prices refuse estimation. No lookup, network
or monetary authority exists; unknown actual cost remains null.

`reqsim run --sample-public-only --data FILE --prompt FILE --schema FILE
--matcher FILE --protocol FILE --provider FILE --pins FILE --agent replay
--seed 0 --out LOCAL_DIRECTORY` is an authored public sample composition.
Additional `--agent literal|ask_all_public|random_edit` and `--repeats N` are
supported. All resource paths are required; no cwd search or bundled-data guess.
The pin JSON must contain data_hash/prompt_hash/schema_hash/matcher_hash/
provider_hash/protocol_hash; each is compared with the selected file's exact bytes.
Prompt decoding preserves newline bytes so D4's prompt hash agrees.

Data is `{scenarios: [{scenario_id, cells: {FULL: PublicScenario,
HIDDEN_NOACCESS: PublicScenario, ACCESS_FREE: PublicScenario,
ACCESS_GATED: PublicScenario}}]}` using D1's strict public model. Paired identity,
register and public bundle must match; the three hidden tickets must match.
The caller supplies the explicit FULL ticket. The provider file is
`{mode: "authored-replay", model: "SAMPLE/replay", outputs: [RAW_JSON_STRING, ...]}`;
each slot gets fresh playback, ledger, in-memory world, controller and runner.
References also require the explicit pinned provider configuration for provenance.
Outputs and durable attempt journals must be under
`%LOCALAPPDATA%/PortfolioBuilder/reqsim/`, outside OneDrive. Existing attempt
journals refuse redispatch. D4 preserves scheduled/pending/aborted slots and halts
on ambiguous started slots. A halted campaign returns exit status 2.

This CLI sample deliberately has no private stakeholder facts or evaluator. Asks
return unavailable unless a trusted composition injects a broker. Sample exports
are labelled SAMPLE / SIMULATED, grade NOT_RUN, inference_allowed false. Completed
sample slots never establish research or product acceptance. D1 schema source
must be integrated before CLI sample execution; missing source fails explicitly.

## Public and model adapters

`compose_public_episode(PublicScenario-as-mapping, cell=..., runner=...,
public_spec=..., broker=...)` is the reusable source composition, with a fresh
world per call closed in finally. It translates D1 `public.fields` into nested
public owners/lexicon/JSON scalar schemas and preserves the original public
fields. A trusted evaluator-side caller selects the ticket and may inject D3's
`StakeholderBroker.for_episode(opaque_trial_id)` callable. The callable receives
the controller's private dict; BrokerState and disclosed_count never enter the
observation. Runtime does not import evaluator code. Automatic private scenario
loading, FULL derivation and trusted grading remain D1/evaluator responsibilities.

`project_model_observation` explicitly selects the D1/controller public envelope,
rejects unknown top-level fields, renames remaining to remaining_caps and nests
D1 fields in tool_schemas for D4's provider grammar. Owner and lexicon maps are
retained/derived there, including legacy controller owners when fields is empty.
Policy, register, roles and prior replies survive. D4's recursive private-key
guard remains the last pre-dispatch boundary. Against D1's integrated recovery
contract at 816497b4bdc48de271e2134efbf757d60661ac5e, Observation.replies contains
stakeholder disclosures only: nonempty receipt -> receipt_id, asked role ->
role_id, and text. Missing receipts never fabricate disclosure rows. The
controller's separate public tool/status history stays in events and its own
history list; an explicit `tool_schemas.public_result_history.results` envelope
also exposes that public feedback to the runner without disguising it as
PublicReply. This history contains controller-generated public tool results,
never broker state or disclosure counts. The ask reference understands both
the original tool-reply format and D1's disclosure rows. This nested history
adapter needs later joined schema/provider execution along with the other seams.

D4's `InvalidModelOutput` consumes a controller call and any recognizable ask/edit
budget. It is always forced invalid, even if a permissive second parse would accept
duplicate keys. Two consecutive invalids abort. Raw output and attempt ID stay in
the trusted runner receipt, serialized as JSON data; they are never executed or
included in the generic invalid reply. `ModelStepLimit` ends with limit_hit and
the last valid register. Ambiguous provider/ledger errors halt as runner_error
without retry and retain D4's ambiguous attempt diagnostics.

Deferred validation: all runtime, unit/integration/replay/conformance tests;
SQLite crash/reopen/concurrent CAS; cap boundary and invalid-output examples;
gate invariance under private-fact changes; oracle/literal grader bounds;
D1 strict-model and D3/D4 seam integration; wheel isolation and CLI execution.
G0/G1/G2, independent custody/verifier/held-out data and studies are PENDING -
needs Roy. This document supplies no execution or publication authorization.
