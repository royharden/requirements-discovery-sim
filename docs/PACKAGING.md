# Packaging and deferred validation handoff

Two wheel source layouts use Python >=3.12 and Hatchling 1.27.0. Runtime dependencies
are pinned to Pydantic 2.11.7 and Jinja2 3.1.6. These are authored candidate pins: no
resolver, install, compatibility run, build or current vulnerability check was performed.
The uv root is a non-package workspace. No `uv.lock` is fabricated. Exact transitive
locking requires later authorized dependency resolution.

`reqsim` packages only `src/reqsim`; `reqsim_eval` packages only `src/reqsim_eval`.
Neither wheel declares the other as a dependency. Runtime code must not import grader,
private evaluator types or sibling apps. Evaluator operations consume explicit exported
records. Existing CLI entry points are `reqsim.cli:main` (D2) and
`reqsim_eval.cli:main` (D1); this package does not implement their dispatch.

Integration seams for those owners: D4 `reqsim.runner.grid.run_grid` consumes an injected
episode runner and a frozen public schedule; `reqsim.runner.estimate.estimate` computes a
Decimal worst-case estimate only. Evaluator metrics live under `reqsim_eval.metrics`;
their names/record shapes are documented in `reqsim_eval/metrics/README.md` and require explicit
CLI adaptation, not guessed imports. Provider paths return raw output/actions and never
apply world effects. One `prompts/model-v1.md` must be hashed identically across cells;
protocol labels and private metadata must not enter public observations. Resolve package
data paths explicitly when installing wheels: the outer prompt/protocol source files are
not silently claimed to be included in either wheel.

## Explicit resources and trusted composition

D1's provisional source puts the public JSON Schema at
`reqsim/schemas/public.schema.json` and the private schema at
`reqsim_eval/spec/scenario.schema.json`. Wheel metadata explicitly includes each
only in its own distribution. These files are present after the authorized D1 integration; their installed
wheel inclusion is not yet verified. Consumers may use
`importlib.resources.files('reqsim.schemas').joinpath('public.schema.json')` (or
the evaluator's `spec` equivalent) for schema bytes. No application import or
resource access was executed in construction.

Prompt, protocol, preregistration and sample/dev scenario data remain explicit
external resources, outside both wheels. A caller supplies absolute paths (or
resolves supplied paths once against its own explicit resource root), reads and
hashes exact bytes, and passes the prompt text and pins to the runner/grid.
No search of cwd, checkout ancestors, home directories or sibling applications;
no installed-wheel claim that those external data files exist. Missing inputs
must refuse. No held-out data is distributed. Preserve the single prompt bytes
for every cell. D2 owns keyless CLI resource arguments/composition; D1 owns
trusted evaluator resource arguments. Neither CLI may silently select a default
sample spec or turn a missing price into zero.

For a D1 `Observation`, D2 explicitly calls
`project_d1_observation(observation.model_dump(mode='json'))` from its injected
projector, or passes the exact already-validated JSON mapping. This projector
renames `remaining` to `remaining_caps`, preserves `fields` with public owners
and lexicon, policy, roles, replies and tool schemas, and refuses unknown or
private metadata before dispatch. It does not accept a whole scenario/spec and
strip its private keys. D2 still owns strict schema validation, terminal/invalid
accounting and the separate `ModelRunner.start` public pins.

The evaluator-only adapters in `reqsim_eval.runner.adapters` accept actual D1
grade output and grid schedule metadata and produce D3's report bundle shape.
See the metrics README for exact mappings and remaining D3 rendering seams.
These are source reconciliations against integrated D1/D2/D3 master
`cbb56097588ff4f3e9d71c2a3bfd29316c66a51d` (INTEGRATION-R4), not a joined
runtime check or frozen contract. D3 owns `grid_report_bundle`; D4 report composition
delegates to it rather than duplicating its schedule/status/column mappings.

The following is a later validation sequence, **not commands run or currently authorized**:

1. Obtain INT/Roy authorization closing the relevant deferred work. Reconcile D1/D2/D3
   APIs and freeze source/protocol/prompt/schedule hashes; satisfy admission prerequisites.
2. Resolve and lock exact dependency closure, build both wheels, inspect contents for
   evaluator/private data leaking into runtime and inspect prompt/protocol distribution.
3. In a fresh environment and empty working directory, install runtime wheel alone;
   confirm evaluator import fails and the runtime keyless journey works. Then install
   evaluator wheel and grade explicit exports. Verify all module origins use installed
   wheels rather than checkout paths. Exercise malformed output and refusal paths.
4. Verify caps, record-only/unknown accounting, crash-resume no-resend, canonical hashes,
   full-slot preservation, paired arithmetic and family bootstrap against hand examples.
5. Run unit/adversarial/leak/replay/format/type checks on exact source; regenerate reports
   and integrity failures. Record counts and failures, not exit status alone.
6. Container parity, network-off/non-root/no-port journey and demo timing require a
   separately authorized infrastructure phase. No Docker/CI/deployment scaffolding is
   authored here. A future image must install built wheels, not checkout imports.
7. Custodian/verifier gates and independent product acceptance remain separate. Static
   construction acceptance cannot replace any of them. No publication without Roy.

Live provider adapters refuse unconditionally in this phase; no optional SDK extra,
credentials, account setup or live path is enabled. S3 adoption is deferred in
[VENDORED.md](VENDORED.md). Licenses are intentionally absent pending RD-15.
