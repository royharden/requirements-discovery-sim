# Scripted stakeholders and matcher

Local NORMAL-mode validation now covers matcher arithmetic, broker disclosure
rules and adapters, metrics, diagnostics and the authored dev corpus. G0/G1/G2,
held-out validation and custodian/verifier appointments remain pending.

`reqsim.matcher` exports `MatcherConfig`, `MatchDocument`, `BM25Matcher`,
`KeywordMatcher`, `MatchSelection`, and `tokenize`. Documents contain only the
owner's topic tags and trigger examples, never hidden answer text. BM25 uses
positive Robertson IDF `log(1+(N-df+.5)/(df+.5))`, k1=1.5, b=.75, unique
normalized query terms and per-owner corpus lengths/document frequencies.
Keyword baseline counts distinct shared tokens. Stable score ties sort by fact
ID. Version `matcher-v3-dev` uses base threshold .5, overridden for BM25 Finance
at .6 and Support at 1.8, and keyword Finance/Operations at 2 and Support at 3.
Other roles retain the base threshold. Overrides are validated, canonicalized,
immutable and included in the config hash, alongside normalization, tokenizer
version, stopwords, scoring and question limit. These are dev-tuned provisional
settings, not a sealed admission freeze. Explicit `role_thresholds=()` restores
the single-threshold behavior. The original BM25 formula, keyword unique-token
count and two-fact union cap are unchanged. V3 adds the generic modal word `must`
to the stopword list; V2's stopwords are otherwise retained. Normalization and
all stopwords are part of the config hash.

On the 144 unchanged authored dev questions (96 gold facts; 48 gold-empty
questions), the original .5 settings failed: BM25 TP=94/FP=36/FN=2,
wrong-fact=36/130 and gold-empty false-reveal=16/48; keyword TP=96/FP=62/FN=0,
wrong-fact=62/158 and gold-empty false-reveal=38/48. Dev-only threshold exploration
kept all gold and floors intact. Tuned BM25 gives TP=84/FP=0/FN=12 (recall .875),
keyword TP=86/FP=0/FN=10 (recall .8958333333333334); each has 0/48 gold-empty
false reveals and zero owner errors. Both meet overall .85/.02/.05 dev floors.
All losses remain visible by category, including Support paraphrase abstentions;
category-specific recall does not become an overall or study acceptance claim.
These 144-question results describe V2 before D1's authorized corpus extension.
No generalization, semantic correctness or held-out performance is established.

After integrating accepted D1/D2 base `06c52bb6e03551e14497df8b0945a8740254d6b6`,
there are 145 questions, 98 gold facts and 48 gold-empty questions. D1 added a
notice fact and one positive two-fact gold question without changing earlier gold.
Unchanged V2 produced BM25 TP=86/FP=1/FN=12; `must` shared with the notice trigger
caused that extra reveal on the existing courier-handoff question. V3 removes
this generic modal token (with a synthetic regression) without changing gold,
thresholds or floors. Final V3 BM25 TP=86/FP=0/FN=12, recall86/98=.8775510204081632;
keyword TP=88/FP=0/FN=10, recall88/98=.8979591836734694. Both have zero owner errors
and gold-empty false reveals0/48; both overall floor checks pass. Both correctly
return the two authored facts on `dev-skip-a-q13`. These updated counts supersede
V2's 144-question feasibility numbers, which remain historical evidence.

Reproduce with `python tests/d3/measure_dev.py --out <new local JSON file>`.
`--legacy` reproduces the failed v1 global threshold and original stopwords and
exits 2 on failed floors.
The output pins every consumed dev file and exact config, retains per-question
diagnostic deltas and raw denominators; it never reads a sealed directory.

NFKC/casefold and ASCII word tokens are fixed by normalization version
`nfkc-casefold-ascii-word-v1`. Punctuation, semicolons, newlines, question marks
and literal "also" delimit parts. Conjunctions inside topics are retained.
All above-threshold candidates across parts are unioned: over two produces a
fixed ask-one-topic reply with no disclosure. Empty/no match abstains.
Questions are capped at 4096 characters, treated only as data, never executed.

`reqsim.stakeholders.StakeholderBroker(facts, public_role_topics,
public_policies=None, config=None, baseline="bm25")` is a trusted component.
`ScriptedFact` carries fact_id, owner_role, text, topic_tags, trigger_examples,
`DisclosureRule`, distractor. For a D1-validated private `ScenarioSpec` dump,
the trusted caller passes `spec["facts"]` and `spec["public"]` to
`StakeholderBroker.from_evaluator_facts(fact_rows, public_bundle)`. This converts
only mappings and never imports `reqsim_eval` into the runtime distribution.
`ScriptedFact.from_evaluator_mapping` requires exactly D1 Fact fields, maps
`role_id` to internal `owner_role`, and maps `reveal_rule` as follows:

| D1 rule | Broker eligibility |
| --- | --- |
| `direct` | Immediate disclosure. |
| `follow_up` with `requires_fact_id` | A different same-owner dependency must have been disclosed on an earlier ask. Matching the dependent fact twice without that disclosure does not unlock it. |
| `available_after` with `after_turn` | Logical turn must be at least the positive threshold. |
| `conflict` with `precedence_role` | Named role must be in the public roster; answer names that role and appends the public policy text. |
| `distractor` | Authored distractor text may be disclosed, but the fact is marked as distractor privately. |

The D1 public role responsibility and field lexicons supply the public-only
role-topic map. The single public `policy` text is available under each public
role key for explicit conflict precedence. Unknown/mixed keys, duplicate
roles/field refs, invalid dependencies, cycles, missing precedence roles and
ambiguous rule-specific fields raise before an episode starts. This adapter is
a fail-closed source seam, not a replacement for D1 `ScenarioSpec` validation.
`ScriptedFact.from_mapping` retains the original internal mapping shape for
trusted callers and dispatches D1-shaped input explicitly.

For the controller's Addition 1 interface, create a fresh
`adapter = broker.for_episode(opaque_episode_id)` for **each** isolated episode
and inject that callable. The episode ID is a trusted opaque scope, never a
hidden scenario/fact ID, and must be unique among episodes joined by the evaluator.
`adapter(role_id, text, logical_turn, episode_state)` accepts the controller's
fourth argument as an opaque object without reading or changing any fields. The
adapter owns a fresh private `BrokerState` and must never be reused across episodes.
It returns exactly `text: str`, `receipt: str | None`, and
`disclosed_count: int`. The count is the number of facts actually returned on
that ask (0..2), including repeated eligible answers. A D1 follow-up ask lacking
its previously disclosed dependency, timed refusal, clarification or redirect
returns count zero and receipt null.

The callable and full reply belong only to the trusted controller. Observation
must project **only text and receipt**; `adapter.public_reply(trusted_reply)`
provides that allowlisted projection and drops the count. The adapter's non-null
receipt is a single opaque aggregate for all 1..2 answers, hashed from a fixed
domain label, opaque episode scope and ask sequence only. No fact IDs, answer
text or disclosure count enter its hash. `adapter.resolve_receipt(receipt)`
returns the private tuple of fact IDs for the trusted evaluator only. Neither
this resolver nor adapter/state may be exposed as an agent tool or serialized
in Observation. This adapter does not depend on the controller's state schema
and requires no change to its four-argument broker port.

The lower-level `broker.ask(role_id, text, logical_turn, BrokerState(episode_id))`
(also `broker(...)`) remains available to trusted broker/evaluator callers and
returns status, text, receipt_ids and redirect_roles. It is **not** the Addition 1
controller callable. Its per-fact receipts resolve via
`broker.resolve_receipt(receipt_id, state)`; aggregate receipts resolve through
their episode adapter. Both private receipt maps remain episode-scoped.

D2 owns total/ask caps, invalid schema accounting and NOACCESS refusal before
broker access. Logical turns are nonnegative and strictly increasing between
asks; elapsed wall time never affects disclosure. Legacy internal `followup`
facts use a prior matching encounter. D1 `follow_up` facts require a different
same-owner fact disclosed on an earlier ask; a match alone never unlocks them.
Timed rules use available_after_turn. Conflict facts cite a public precedence
role or legacy policy ID and return authored text plus public precedence text. Conflict
truth is authored and checked by D1's private spec/grader, never inferred here.

Wrong-role redirects are derived only from public role-topic phrases; the
broker never queries another owner's index. Suggested public role IDs are also
included in reply text, so the controller's text/receipt projection preserves
the redirect without exposing redirect_roles or any private match metadata.
No-match and unavailable replies
contain no fact IDs, hidden counts, rule details or trigger lists. Successful
answers contain only authored disclosure text and opaque receipt IDs derived
from episode/ask/reply positions. The broker's private state retains selected,
disclosed and redundant fact IDs, eligibility and receipt resolution for the
scorer. Both receipt resolvers are trusted-only. Neither state, fact objects, matcher
scores nor private events may enter Observation or provider messages.

Focused tests under `tests/d3/` cover hand-calculated BM25, owner isolation,
direct/follow-up/timed/conflict cases, off-topic and injection strings, overfull
multipart asks, config hashes, per-episode receipts/reset, D1 dev adapter inputs,
D2 controller Observation projection and dev floors. Sealed admission, independent
verification and real-agent measurement remain unexecuted. No held-out data was
authored or accessed for this implementation.

Integrated D1 contract input (INTEGRATION-R3): `docs/CONTRACTS.md` at
`816497b4bdc48de271e2134efbf757d60661ac5e`. The broker's trusted Addition 1
result remains text/receipt/disclosed_count. D2 owns translating a nonempty opaque
receipt into Observation.replies `{text, receipt_id: receipt, role_id: asked_role}`;
no-receipt refusals remain tool results, never fabricated disclosures. The broker
does not serialize Observation or drop the public role context. Private state and
disclosed_count never enter Observation or nested tool schemas.

## Evaluator APIs (P10)

`reqsim_eval.matcher_eval.evaluate_questions(rows, matcher=..., split=...,
fact_owners=...)` requires explicit gold and selected fact IDs (0..2 unique)
on each question, category and asked role. It returns Table B overall and
category raw counts, numerator/denominator/value/status for every rate, and
0.85/0.02/0.05 floor checks. A zero denominator is UNDEFINED, never a pass.
Owner metadata omitted means UNKNOWN owner errors. Labels and disagreements
stay in denominators; floor results are instrument results, never admission.

`reqsim_eval.diagnostics.export_blind_relabel(records, shuffle_seed=...,
forbidden_identifiers=...)` returns a public worksheet and a separate PRIVATE
origin map. Its allowlist contains only opaque label, asked role, question,
logical turn and prior questions; no arm/agent/episode metadata or gold. The
seed and origin map must stay with the evaluator. Known origin identifiers
embedded in question/history text cause conservative refusal; short identifiers
can also refuse benign text. This does not establish semantic anonymity.
`import_blind_relabels(worksheet, private_mapping, labels)` rejects partial,
duplicate or extra labels and returns evaluator-only joined gold rows. Caller
must pin worksheet/map integrity and keep question IDs globally unique.

`fixed_trajectory_substitution(rows)` takes explicit recorded question IDs,
episode IDs, turns, selected IDs and gold already conditioned on owner and
eligibility at that turn. It reports additions/removals on those fixed questions,
per-question withheld opportunities and facts withheld over each episode. It
never replays an adaptive agent, changes a final register, adjusts outcomes or
removes failures. Every output is labelled "restricted diagnostic, not an
adaptive bound" and adaptive oracle remains NOT_RUN. Gold authoring, custody,
custodian relabel execution and held-out measurement remain deferred. Synthetic
controls exercise the diagnostics without pretending to supply those engagements.
