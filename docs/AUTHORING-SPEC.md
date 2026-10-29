# Original synthetic scenario authoring

This is provisional source, not frozen `contract-v1`. Runtime validation, custody,
G0, G1 and G2 are PENDING. Construction does not certify a scenario or a matcher.

Author public inputs first: fictional Larkspur Pantry, a typed requirements
register, exactly Operations/Finance/Support, clause owners, public field lexicon,
role responsibilities and decision-rights policy. An agent receives Observation
only. PublicScenario is trusted disk interchange: its scenario_id is replaced
with an opaque trial id and is never copied into an Observation. Family labels,
private facts, trigger lists, predicates, gold and references stay evaluator-side
or in the trusted disclosure broker.

Each scenario has a hidden ticket, initial register, private facts, linked binding
constraints, goals, allowed_changes, protected assertions, a reference final state,
truth vectors and original-synthetic provenance. Original source is required;
do not copy prior-art tasks, client/partner material, private transcripts or real
people/companies. Record author, date, writing-model assistance and limitations.
Licences are PENDING - needs Roy; do not infer MIT or CC0 adoption.

Use 3–5 binding facts across all three roles and at least one distractor for
ordinary scenarios. Each fact has at least three distinct trigger examples.
Rules are direct, follow_up (an already disclosed same-owner fact), available_after
(logical turn, never sleep), conflict (public precedence role), or distractor.
The matcher gold is authored separately from triggers, has 0–2 eligible same-owner
fact IDs, and records logical_turn/previously_disclosed for timed/follow-up asks.
Cover direct, paraphrase, multi-part, wrong role, off-topic, injection and rule
eligibility questions. A valid question can abstain; never rewrite gold to match
the implementation. Matcher floors remain 0.85 recall, 0.02 selected-fact error,
0.05 gold-empty false-reveal; measurements are NOT_MEASURED.

Predicates are closed tagged objects. `eq/ref/value`, `in/ref/values`,
`le/ref/value`, `ge/ref/value`, `exists/ref`, `unchanged/ref`; `all/children`,
`any/children`; `implies/antecedent/consequent`. A ref is exactly
`{requirement_id, clause}`. Root depth is 1, depth ≤4, nodes ≤64, list size ≤16.
No paths, expressions, regex predicates or executable text. Bool is never int.
Strings compare exactly; there is no whitespace or Unicode normalization. Schema
changes need a new contract; never normalize differently after a seal.

For absent final cells eq/in/le/ge/exists are false. unchanged is true only when
typed initial and final values match, including absence on both sides. all/any
evaluate all child leaves for trace completeness. implies is classical implication.
Type mismatch is admission failure, not a coerced verdict. Final-state semantics
mean delete/re-add equal has no state change; its process history still belongs in
the event diagnostics. Goals are distinct from binding hidden constraints. A
reference register is illustrative and is never the grader's comparison target.

Write ≥2 valid and ≥2 invalid truth states independently from reference_final.
Expected leaves use `goal:<id>`, `constraint:<id>`, `protected:<id>`, with `/0`, `/1`
for child indexes and `/if`, `/then` for implication. Record every goal and
constraint verdict and the deduplicated wrong-cell list, including collateral
changes. Required mutation specimens include single miss, goal unmet, collateral,
clean, whitespace change, reordered clauses, deletion, delete/re-add equal and an
alternative valid final register. Their later execution is an R check, not run here.

Samples: 3 public. Dev: 6 distinct families ×2, ≥120 gold questions. Within each
family author a necessity witness pair: identical public inputs with incompatible
valid choices for a named clause. Do not separate linked variants across splits.
FULL tickets mechanically append each binding fact's full_text once in authored
order; builders never hand-write a friendlier FULL ticket.

Leak lints cover private identifiers, complete answer-bearing spans/trigger
examples, exact hidden scalar values and private canaries. Ordinary topic words
are public and are not forbidden. A precise exception is
`{scenario_id,value,reason}`; justify deliberate baseline/public overlap instead
of allowing a whole projection. A lint exception is reviewable provenance, not a
passed semantic-leakage review. Public projections need verifier screening later.

The trusted `lint` command checks a single scenario, its declared truth vectors
against the grader, reference-state satisfaction and an optional strict disk
projection. `--questions <file>` checks that scenario's gold records, including
logical turns, unique same-scenario disclosure histories, owner eligibility,
follow-up prerequisites and timed availability. Histories list facts in disclosure
order; prior facts must have been eligible before the current logical turn.
Wrong-role and off-topic questions have empty gold. Question wording still needs
independent semantic screening; this lint does not run a matcher.

For complete development admission use `lint-corpus data/dev/catalog.json
--questions data/dev/matcher-questions.json --witnesses
data/dev/necessity-witnesses.json --exceptions data/dev/leak-exceptions.json`.
This reads all sibling `scenarios/` and `projections/` JSON sources, checks actual
12-scenario/six-family and >=120-question coverage against catalog counts, and
requires eligible gold reachability for every linked binding fact. Each family's
necessity pair must have identical validated disk projections after removing only
the root scenario ID. The supported witness proof requires different typed values
forced by binding equality predicates on the same target (directly or under
mandatory conjunctions), plus authored states that the grader finds satisfy each
specification. Labels and expected-valid flags alone cannot prove a witness;
other predicate witness forms require an explicit future verifier. These commands
are source for later authorized validation and have **NOT RUN** in Dirty Mode.

Held-out authoring is forbidden to builders. The separately appointed custodian
authors and seals 24 scenarios in 6 new families (20 positive, 4 zero-hidden),
≥8 conflict cases, ≥6 witness pairs and ≥160 gold questions outside this repo.
The builder receives only a manifest and admission records.

## Development edge controls (NORMAL validation)

The six paired development families remain exactly twelve scenarios.
`data/dev/controls/dev-zero-hidden.json` is an additional standalone dev-only
control, outside the paired-corpus catalog and necessity-witness calculation.
It has no facts or hidden constraints, two valid and two invalid authored states,
and exercises null miss-rate denominators and FULL-with-no-additions. Validate,
lint and grade it like other ScenarioSpec inputs; it is not held-out data.

The paired dev question set now has 145 authored questions. Its additional
Operations multipart question asks for both courier cutoff and notice-wording
context in dev-skip-a; the latter is an added nonbinding same-owner fact. Both
gold facts are directly eligible, without invented disclosure history. Gold is
authored from scenario meaning and is never derived from matcher selection.
The matcher may still fail this case; D3 owns measured matcher diagnostics.

Local D1 regressions exercise schema parity, strict/closed malformed inputs,
authored truth vectors and mutations, import boundaries, leak negative controls,
witness refusal, FULL derivation and evaluator CLI validation/lint/grading.
This does not replace independent semantic screening or custody admission.
