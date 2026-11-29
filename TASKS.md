# OWNERA Tasks

## Active

- [ ] Run full CI on the integrated branch and fix combined integration failures.
- [ ] Add a trusted plan/spec provider that turns accepted assignments into owner-reviewable bounded ExecutionPlans; no marketplace text may become shell commands.
- [ ] Connect MainAgentCycle to owner-approved execution specs, bounded worker dispatch, independent review, and recovery.
- [ ] Connect worker runtime execution to workforce task transitions and content-addressed artifact registration.
- [ ] Complete an end-to-end paid-work flow from discovery through owner-approved bid, assignment, execution, evidence review, delivery, and settlement reconciliation.
- [ ] Map authoritative marketplace payout terms to the verified settlement ledger; confirm whether NEAR NEP-141 is actually used or whether Stripe/another USDC rail requires a different verifier.
- [ ] Add realized revenue/cost accounting and settlement reconciliation.
- [ ] Add deployment smoke checks and service health/restart tests for Ubuntu 22.04.
- [ ] Inventory existing Gensyn2 OWNERA services and data before any production migration.

## Completed in integration branch

- [x] Read-only Immunefi and OpenRadar discovery adapters with evidence capture.
- [x] Paid-work intake and conservative economic qualification.
- [x] NEAR Agent Market synchronization, assignment ingestion, research collection, dossier generation, bounded bidding, and delivery retry workflow.
- [x] CLI package entrypoint.
- [x] Deterministic Main Agent cycle orchestrating independent discovery/reconciliation steps, continuing after step failures, and persisting integrity-hashed cycle reports.
- [x] Safe Main Agent CLI defaults: dry-run bidding, no delivery retries, no worker execution.
- [x] Hardened oneshot service/timer template for periodic read-only Main Agent cycles.
- [x] Deterministic execution-readiness gate.
- [x] Stable digest derived from the actual ExecutionPlan.
- [x] Plan-bound persistent qualification, proposal drafting, and owner approval.
- [x] Approved digest carried into order evidence and workforce task snapshots.
- [x] Worker request/result carry plan digest; task submission rejects mismatches.
- [x] Quality-gate reports preserve the approved digest.
- [x] Read-only NEAR NEP-141 payout verification with strict signer/token/recipient/amount checks.
- [x] Separate NEAR_RPC_VERIFIED settlement records with idempotency, duplicate-transaction protection, accepted-amount caps, and hash-chained event verification.
- [x] Owner settlement control requires canonical accepted-order payout terms before recording NEAR-verified receipts.
- [x] Standalone paid-work branch CI passed: 340 passed, 9 skipped.
- [x] Standalone plan-binding branch CI passed: 252 passed, 9 skipped.
