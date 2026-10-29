# Scripted stakeholders and matcher

Construction source only; runtime unverified. No matcher measurements or floor
passes exist. G0/G1/G2 and custodian/verifier appointments remain pending.

`reqsim.matcher` exports `MatcherConfig`, `MatchDocument`, `BM25Matcher`,
`KeywordMatcher`, `MatchSelection`, and `tokenize`. Documents contain only the
owner's topic tags and trigger examples, never hidden answer text. BM25 uses
positive Robertson IDF `log(1+(N-df+.5)/(df+.5))`, k1=1.5, b=.75, unique
normalized query terms and per-owner corpus lengths/document frequencies.
Keyword baseline counts distinct shared tokens. Stable score ties sort by fact
ID. Both defaults use provisional threshold .5; these are unmeasured settings
to tune on dev and freeze before any sealed admission. Config hashes include
normalization, tokenizer version, stopwords, scoring and question limit.

NFKC/casefold and ASCII word tokens are fixed by normalization version
`nfkc-casefold-ascii-word-v1`. Punctuation, semicolons, newlines, question marks
and literal "also" delimit parts. Conjunctions inside topics are retained.
All above-threshold candidates across parts are unioned: over two produces a
fixed ask-one-topic reply with no disclosure. Empty/no match abstains.
Questions are capped at 4096 characters, treated only as data, never executed.

`reqsim.stakeholders.StakeholderBroker(facts, public_role_topics,
public_policies=None, config=None, baseline="bm25")` is a trusted component.
`ScriptedFact` carries fact_id, owner_role, text, topic_tags, trigger_examples,
`DisclosureRule`, distractor. `from_mapping` is a provisional adapter, not a
second ScenarioSpec validator; D1 owns strict source contract reconciliation.

Construct `BrokerState(episode_id)` for each isolated episode. Inject
`broker.ask(role_id, text, logical_turn, state)` (also `broker(...)`) into the
controller. It returns exactly status, text, receipt_ids and redirect_roles.
D2 owns total/ask caps, invalid schema accounting and NOACCESS refusal before
broker access. Logical turns are nonnegative and strictly increasing between
asks; elapsed wall time never affects disclosure. Matched first follow-up asks
record an encounter without revealing; the next eligible match reveals. Timed
rules use available_after_turn. Conflict facts cite an existing public policy
ID and return their authored answer plus that public precedence text. Conflict
truth is authored and checked by D1's private spec/grader, never inferred here.

Wrong-role redirects are derived only from public role-topic phrases; the
broker never queries another owner's index. No-match and unavailable replies
contain no fact IDs, hidden counts, rule details or trigger lists. Successful
answers contain only authored disclosure text and opaque receipt IDs derived
from episode/ask/reply positions. The broker's private state retains selected,
disclosed and redundant fact IDs, eligibility and receipt resolution for the
scorer. `resolve_receipt` is trusted-only. Neither state, fact objects, matcher
scores nor private events may enter Observation or provider messages.

Static construction review cannot establish isolation or determinism at runtime.
Deferred checks include hand-calculated BM25 arithmetic, direct/follow-up/timed/
conflict cases, owner errors, off-topic and injection strings, overfull multipart
asks, repeat hashes, per-episode reset, D1 adapter conformance, D2 controller
integration, matcher floors and sealed-data admission. No held-out data was
authored or accessed for this implementation.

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
relabel execution and all measurement remain deferred.
