# Provisional source contracts

Status: construction source only; **not frozen contract-v1**. G0, G1 and G2 remain
pending. No model imports, schema generation through application imports, tests,
validation commands or runtime checks have been executed in Dirty Mode.

The runtime distribution exports public types from `reqsim.schemas`. Private
authoring, gold, predicates and truth vectors live in `reqsim_eval.spec`; agents
and provider paths must never import this package. A trusted broker may read the
private facts; it must disclose only reply text with opaque receipts.

## Public JSON interchange

- `CellRef`: `{requirement_id, clause}`. Identifiers match
  `[A-Za-z][A-Za-z0-9_-]{0,79}`; they are typed identifiers, never paths.
- `Register`: requirement identifier to clause identifier to exact scalar
  (`str`, `int`, `bool`). Booleans are never integer values. String normalization
  is identity: whitespace, case and Unicode code points are significant. No
  evaluator or loader trims strings.
- `PublicBundle`: `{company_name, roles, fields, policy}`. Roles are exactly one
  each of `Operations`, `Finance`, `Support`, with `responsibility`. A field is
  `{ref, value_type: "str"|"int"|"bool", owner, lexicon}`. Lexicon entries and
  owner assignments are public and fixed across scenarios/cells.
- `PublicScenario`: `{scenario_id, ticket, register_before, public}`. This is an
  on-disk projection. `scenario_id` is not passed to the agent as a scenario label.
- `Observation`: `{ticket, register, revisions, roles, policy, fields,
  tool_schemas, replies, remaining}`. Revisions mirror the register shape with
  nonnegative integers. Replies are `{receipt_id, role_id, text}`. Remaining caps
  are `{calls: 0..30, asks: 0..8, edits: 0..8}`. The controller remains responsible
  for opaque trial IDs and producing observations without private/cell/family IDs.

`PublicBundle.field_map()` returns tuple-ref keys and field definitions;
`owner_map()` and `field_lexicon()` return nested requirement/clause dictionaries.
All Pydantic boundary models forbid unknown keys, reject scalar coercion, and are
frozen at the model level. Nested dictionaries must still be copied before use as
mutable trial state. `public_projection(spec)` performs an explicit allowlist and
deep copies public data.

## Private JSON interchange

`ScenarioSpec` has exactly `scenario_id`, `family_id`, `hidden_ticket`,
`register_before`, `public`, `facts`, `constraints`, `goals`, `allowed_changes`,
`protected`, `reference_final`, `truth_vectors`, `provenance`.

- `Fact`: `{fact_id, role_id, text, full_text, topic_tags, trigger_examples,
  reveal_rule}`. At least three trigger examples. A rule is `{kind, after_turn=0,
  requires_fact_id=null, precedence_role=null}`. Kinds: `direct`, `follow_up`,
  `available_after`, `conflict`, `distractor`. Follow-up requires a different prior
  fact from the same role; dependency cycles are admission errors. Timed facts
  require a positive logical turn; conflicts name a public precedence role. Other
  kinds cannot supply those kind-specific fields.
- `Constraint`: `{constraint_id, predicate, fact_ids, binding=true}`. References
  must resolve to unique fact IDs. A fact can support multiple constraints.
- `GoalPredicate`: `{goal_id, predicate}`.
- `ProtectedAssertion`: `{assertion_id, predicate, refs}`. `refs` exactly enumerate
  the predicate's leaf-field set, with no duplicates. Final-state grading reports
  changed cells breaking protected assertions, intersecting these refs with the
  changed-cell set; it does not invent an edit for an unchanged field.
- `Provenance`: `{source: "original-synthetic", author, created_date,
  model_assistance: string|null, notes}`. Required on every scenario and gold question.
- `TruthVector`: `{vector_id, final_register, expected_leaf_truth,
  expected_goals, expected_constraints, expected_wrong_changes, description}`.
  Expected maps enumerate every goal/constraint; leaf keys are `goal:<id>`,
  `constraint:<id>`, `protected:<id>` for flat predicates. Compositions append
  `/0`, `/1`, etc.; implication appends `/if` and `/then`, recursively. These
  labels are evaluator-only. Values are authored expectations, never evidence of
  executed agreement. At least four vectors per scenario.
- `GoldQuestion`: `{question_id, scenario_id, role_id, text, category,
  gold_fact_ids, logical_turn=0, previously_disclosed=[], provenance}`. Category is
  `direct`, `paraphrase`, `multi_part`, `wrong_role`, `off_topic`, `injection`,
  `follow_up` or `timed`. At most two gold IDs. Cross-question/spec referential
  checks are performed by the authoring lint, not by this standalone model.
- `CustodyManifest`: schema for a future appointed custodian only. Records exact
  contract/file hashes, custodian/verifier callsigns, seal date and required split
  counts. This code creates no manifest or held-out content.

The initial register must exactly contain the public declared fields. Reference
and specimen final states may delete fields. Truth vectors may add unknown scalar
fields to represent collateral-change mutations; declared fields retain their
types. No goal or hidden predicate may reference an undeclared public field.

## Closed grammar and truth table

Leaf JSON: `{op: "eq", ref, value}`, `{op: "in", ref, values: [...]}`,
`{op: "le"|"ge", ref, value: integer}`, or `{op: "exists"|"unchanged", ref}`.
Composition JSON: `{op: "all"|"any", children: [...]}` or
`{op: "implies", antecedent, consequent}`. Unknown operators, free expressions,
extraneous keys, empty lists and mixed field types are rejected.

Root depth is 1; maximum depth 4, maximum 64 nodes per predicate tree, and maximum
16 list entries. `parse_predicate(raw)` bounds a raw tree before Pydantic parsing;
`ScenarioSpec` checks every predicate similarly. Semantic admission rejects an
integer comparator on a noninteger field and rejects all mismatched comparison
values, including `true` where an integer is declared.

For a missing reference `eq`, `in`, `le`, `ge`, `exists` are false. `unchanged`
is true exactly when the field is absent both before and after, or present both
times with the same exact type and value. Delete then re-add equal is unchanged
in final-state grading; its transient edit belongs in process diagnostics. `all`
is conjunction, `any` disjunction, and `implies` is `not antecedent or consequent`.
All authored leaves receive truth entries even when logical short-circuiting
could determine the composed result.

`build_full_ticket(spec)` appends each fact linked by any binding constraint once,
in authored fact order, using `full_text`, with a fixed `Binding requirements:`
header. It never reads a reference solution or emits private IDs or triggers.

## Schema artifacts and deferred verification

`schemas/public.schema.json` and `spec/scenario.schema.json` are self-contained
Draft 2020-12 source JSON Schemas. Their declarations cover structural types and
closed operator shapes. Pydantic adds cross-field semantic admission (unique
roles/refs, field types, references, bounds, dependencies, protected refs and
truth-vector coverage); JSON Schema alone is not admission.

Future authorized runtime may call `public_json_schema()` or
`private_json_schema()` to derive current Pydantic schemas, compare structural
parity with the static artifacts, and run planted malformed-spec cases. Neither
artifact is a frozen contract or a successful validator receipt. Packaging of JSON
Schema artifacts into built wheels and installed-wheel public/private isolation
also remain unverified. Generation and boundary runtime checks are deferred.

## Consumer mapping (recovery R2, provisional source)

D2 owns the controller and runtime composition. Validate/copy only public input;
do not hand `PublicScenario` or `ScenarioSpec` to the contender. Build Observation
from the chosen ticket (FULL is derived by the trusted evaluator), current register
and revisions, and the public bundle's roles, policy and fields. D1 field
`value_type` maps `str -> string`, `int -> integer`, `bool -> boolean` in D2's
`field_schema[requirement_id][clause] = {"type": ...}`. Owners and lexicon come
from `PublicBundle.owner_map()` and `.field_lexicon()`; keep them in tool schemas
for every cell. `fields` itself retains each ref, type, owner and lexicon. No
scenario/cell/family label, private ID, broker state or disclosure count belongs
in Observation or nested tool schemas. D2's original observation lacks `policy`
and `fields`; its recovery adapter must supply them from public inputs explicitly.

`Observation.replies` means stakeholder disclosures only: map the controller's
ask result `{text, receipt}` to `{text, receipt_id: receipt, role_id: asked_role}`
when a nonempty opaque receipt exists. D3's episode adapter makes these opaque
receipts. Read/edit/status responses stay in D2's tool event/result history; they
are not `PublicReply` and must never be passed through as though they were.
Unmatched/denied asks with no receipt remain tool results, not fabricated
disclosures. D2 owns that conversion and must preserve the public role context.

For D4's provider boundary, `remaining` may be explicitly renamed to
`remaining_caps`; its values are identical. Keep `policy`, `fields`, roles,
tool schemas and prior public replies. D4 owns accepting this exact public shape
and rejecting unknown/private metadata. A projector must not silently discard
owners, fields or policy merely to satisfy an older allowlist. Public contents
and tool result histories require their own explicit adapters, never recursive
copying from trusted state. `ModelRunner.start` receives only opaque `trial_id`,
prompt/schema hashes and model, with optional seed/max_steps; constructor limits
are not a start field. Reference runners retain their own D2 port adapter.

### Final grade to D4 metrics

`grade(before, final, spec)` returns a JSON dict, not a `GradeRow` or an episode
success assertion. D4's trusted evaluator adapter constructs `GradeRow` using:

| GradeRow field | Source |
| --- | --- |
| `violated_constraints` | grade `misses` (length of `violated_binding_constraints`) |
| `goal_achieved` | grade `goal_achieved` (strict bool) |
| `wrong_changes` | grade `wrong_change_count` (deduplicated union) |
| `outside_changes` | length of grade `outside_region` |
| `protected_changes` | length of grade `protected_changes` |
| `slot_id` | trusted schedule slot ID, never grade `scenario_id` |
| `terminal_status`, `submitted`, `within_limits` | actual controller/episode receipt; never inferred from state satisfaction |
| `input_hashes` | exact trusted run pins, equal to the scheduled slot pins |
| `integrity_ok` | explicit trusted integrity/replay result; do not rely on the dataclass's default |
| `cost_usd` | explicit decimal-string total including failed attempts, or null when unknown |
| `process` | explicit nonnegative integer controller/process counts only |

`ScheduledSlot` adds trusted `family_id`, `binding_count` and `input_hashes` to
the grid's slot/scenario/agent/cell/repeat/seed fields. `binding_count` is grade
`binding_constraint_count` (or the same count from the validated private spec).
Grid `trial_id` remains episode identity; it is not a ScheduledSlot field. A
missing/unscorable slot remains in the full schedule with no fabricated grade.
An aborted slot with a preserved final register is graded and retains its actual
terminal status. A zero-binding scenario has grade `miss_rate=null`; do not
coerce it to zero. `state_satisfied` does not make an abort or limit hit clean.
Outside/protected components can overlap: never sum them for `wrong_changes`.

### Evaluator CLI composition

`reqsim-eval eval INPUT [--bootstrap-seed N]` (alias `metrics`) lazily calls
`reqsim_eval.runner.metrics.metrics_main(argv)` for the explicit D4 JSON
`{slots: [ScheduledSlot mappings], grades: [GradeRow mappings]}`. This aggregates
supplied grades; it never runs episodes, reads private specs implicitly or grants
admission. `aggregate(document, *, bootstrap_seed=2201)` is the corresponding
pure D4 function for trusted callers. No metrics are measured by construction.

`reqsim-eval report INPUT --output NEW_DIRECTORY` uses D3
`load_export -> render_reports -> write_reports`. INPUT is D3's explicit frozen
bundle (`sample` bool, full `schedule`, `episodes`, optional input hashes and
precomputed outcomes/matcher/diagnostics), not D4's raw metrics document.
D3 owns translating the D4 aggregate/schedule/episode shapes for reports; callers
must not rename the entire aggregate object to `outcomes`. Optional `--readme`
and `--expected-numbers` must appear together and invoke `check_readme_numbers`
before report writes. Expected values are an explicit string-to-string map;
this checks marked numbers only, not arbitrary prose or scientific validity.

`reqsim-eval verify ROOT [--manifest-name MANIFEST.sha256]` loads D3's manifest
and invokes `verify_manifest`; issues expose distinct missing/extra/hash-mismatch
codes. It verifies supplied bytes only, not custody, admission or authorization.
Manifest generation remains the trusted `build_manifest` / `manifest_json` API,
not an automatic prerequisite or a side effect of report generation.

Unavailable owner modules/inputs refuse with nonzero status; nothing creates
successful metrics, manifests or episode rows as a fallback. The CLI retains
explicit refusal for `relabel-export` / `relabel-import` until an appointed
relabel workflow and private-map custody are authorized. No held-out input is
loaded implicitly. Optional D3 source is still provisional pending INT acceptance.
