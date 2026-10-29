# Synthetic development corpus

This is authored source material, not measured research. Runtime validation, grading,
matcher evaluation and independent screening have **NOT RUN**. G0/G1/G2 remain pending.
No held-out material is authored or stored here.

`public/company.json` defines the fictional company, three roles, owner map, typed
field lexicon and public decision policy. `public/register.json` contains 30 requirements
and 42 typed clauses. `public/projections/` and `dev/projections/` are the only scenario
payload sources: ticket, initial register and public company bundle, plus the on-disk
scenario ID. The loader must strip that ID from per-step observations. These projections
omit family labels, fact IDs, triggers, predicates, references and gold.
Do not hand a whole scenario source file to an agent.

`public/samples/` contains three explicitly SAMPLE evaluator examples. Although located
under public source data, these files contain private evaluator fields and must never be
loaded into an agent observation. Samples share the development domain and are not an
independent split. `dev/scenarios/` contains 12 development scenarios in six families:
delivery skip, ingredient substitution, subscription pause, address reroute, gift transfer
and cancellation. All fixtures are wholly synthetic; the stated company name is a
working name whose publication check remains pending.

Each scenario has three binding facts across Operations, Finance and Support and one
nonbinding distractor. Rules include direct disclosure, same-owner follow-up, logical
availability and owner precedence. Each fact has three trigger examples. An address
scenario includes conflicting non-owner advice, resolved by the public clause-owner
policy. No fact text or action grants permission to execute a command.

Every scenario includes two authored valid final states and three authored invalid
states: unmet public goal, one hidden cutoff violation and collateral audit modification.
Expected truth values are authored separately from the illustrative reference register;
the alternate valid state deliberately differs from that register. These are specimens,
not independently verified truth. Final-state grading must not compare to the reference.

`dev/necessity-witnesses.json` identifies six pairs with identical public ticket/register/
company payloads and incompatible exact operational cutoff obligations. It records why
both cannot be satisfied by one final register. All paired instances remain within dev.
The pairs require later runtime and independent semantic screening.

`dev/matcher-questions.json` contains 144 separately worded questions with authored gold:
direct, paraphrase, multipart, wrong-role, off-topic, injection-bearing, follow-up and
timed categories. Gold has at most two IDs per question (currently at most one).
Eligibility history/turns are explicit. Questions do not reuse trigger-example sentences.
Questions exercise rule eligibility as well as matching; consumers must distinguish
semantic match quality from final disclosure eligibility.

`dev/leak-exceptions.json` is an empty per-scenario exception list: no exact hidden
constraint scalar value is deliberately exposed as a public scalar answer.
`public/source-boundary-notes.json` documents shared public vocabulary and the boundary
around deliberately published SAMPLE evaluator files. Those notes are not executable
exemptions from projection leakage lint.

Provenance in every scenario and question records original synthetic authorship and
GPT-6.1 Sol assistance. No prior-art corpus, real client, real person, transcript or
Gauntlet assignment text was used. Data licence is **PENDING - needs Roy (RD-15)**;
no CC0 or other licence is implied. USD 0, no keys and no live calls.
