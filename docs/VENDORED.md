# Reuse and ledger adoption status

**No third-party or sibling-app code has been vendored by this construction package.**
No S3/M9 checkout access was granted. There is no validated money authority. The local
ledger adapter records keyless attempt lineage/status only; live provider calls refuse
unconditionally. An estimate is not reservation or spending approval.

The promoted plan records historical, unverified S3 candidate evidence: commit
`a72d23a00c8e082cc7dba9432105c86d371bfc4b`, ledger SHA256
`e8fa17effa52c9e98249cac06fc030a946fd599391fc86370b91095672b132e3`, and an MIT
license attribution to Roy Harden. These are plan inputs, not a fresh provenance check,
license decision, materialized closure manifest or successful adoption receipt.

Before S3 adoption, obtain a scoped read grant, verify full commit and dirty state,
recompute the minimal import closure, verify rights, then map each source file/hash to
`reqsim/shared/s3/`. Bring tests, fixtures and conftest with an explicit import-only
mechanical diff; do not call changed tests byte-unchanged. Never copy SDK transports or
the entire S3 app. Record mappings, hashes and transformation here only after they exist.

Deferred acceptance: reject importing the original app; inspect installed-wheel module
origins from an empty working directory; run vendored and consumer conformance suites.
Conformance must establish reserve-before-dispatch/cap refusal, crash/reopen no-resend,
unknown settlement, retry lineage, idempotent settlement, Decimal arithmetic, 30-step
multi-attempt accounting and no import/network side effects. None was run in Dirty Mode.
Only passing both guards and conformance can support adoption. M9 is a separately
reviewed fallback only if S3 fails; absent a passing candidate, remain record-only.
