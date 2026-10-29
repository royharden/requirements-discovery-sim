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
their final names/record shapes are recorded in D4's READY report and require explicit
CLI adaptation, not guessed imports. Provider paths return raw output/actions and never
apply world effects. One `prompts/model-v1.md` must be hashed identically across cells;
protocol labels and private metadata must not enter public observations. Resolve package
data paths explicitly when installing wheels: the outer prompt/protocol source files are
not silently claimed to be included in either wheel.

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
