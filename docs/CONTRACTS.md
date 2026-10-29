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
