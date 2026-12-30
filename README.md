# Requirements Discovery Sim (M22)

Source construction for a keyless, replayable requirements-change instrument set in the
fictional meal-kit company Larkspur Pantry. Operations, Finance and Support disclose
authored facts through scripted rules and a measured question matcher. A separate grader
checks a final typed requirements register for hidden-constraint misses, unmet goals and
collateral changes.

**NORMAL local validation; no study acceptance.** Keyless SAMPLE execution and local
regression checks now run. Any fixture/replay output carries a SAMPLE / SIMULATED
label. Custodian/verifier admission gates, held-out studies and publication of study results remain
pending. Validation commands and their scope are in [PACKAGING.md](docs/PACKAGING.md).

The runtime distribution `reqsim` owns world effects, agents, providers and grid
scheduling. The separate `reqsim_eval` distribution owns private grading, metrics and
reports. The runtime has no evaluator dependency. Both consume explicit exports; neither
imports a sibling app. Live providers refuse unconditionally in this phase, without
reading environment variables, approvals or keys. Accounting is record-only; S3 ledger
adoption and money authority are unverified ([vendoring status](docs/VENDORED.md)).

The intended comparison has four cells: FULL, HIDDEN_NOACCESS, ACCESS_FREE and
ACCESS_GATED. One [model prompt](prompts/model-v1.md) serves all cells; public inputs and
available tools determine the interaction. The owner-and-field gate is **policy
assistance**: an unhelpful field-naming question can still unlock an edit. Matcher
refusals and wrong disclosures remain visible and never adjust the final grade.

This project does not claim a general company benchmark, a workplace composite,
leaderboard, hiring score, soft-skill measure, or rating of a person. TheAgentCompany,
Ambig-SWE / InteractiveSWEAgents and tau2-bench are prior art, not incorporated code or
data. Full/Hidden/Interaction is not claimed as a new ablation. Earlier Bolt #20 is
overlap context only; no code is reused from it.

Read [protocol](eval/protocol.yaml), [preregistration](eval/PREREGISTRATION.md),
[limitations](docs/LIMITATIONS.md), [data card](docs/DATA-CARD.md) and
[packaging/validation handoff](docs/PACKAGING.md). `uv.lock` is resolver-generated;
`uv sync --locked --all-packages --python 3.12` installs the workspace and test tools.
Run `uv run --no-sync pytest tests/d4` for provider, record-only recovery, full-slot
grid, paired/bootstrap controls and the public SAMPLE campaign. Public sample data,
prompt and protocol are explicit external inputs; they are not embedded in wheels.

All broader owner decisions remain pending: custody and independent verification,
held-out data, study/model selection and spending, source rights, publication of study results and
deployment. The source repository is public. USD 0; no accounts, keys or model calls. The private outer
coordination shell holds the authoritative plan, admission and decision records.
