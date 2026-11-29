# OWNERA Tasks

## Active

- [ ] Build a real application entrypoint and long-running Main Agent/control-loop process; do not install a systemd unit until it exists and is tested.
- [ ] Integrate permitted external paid-work sources and preserve source provenance/terms.
- [ ] Implement owner-approved outbound proposal submission and record external responses.
- [ ] Connect worker runtime execution to workforce task transitions and content-addressed artifact registration.
- [ ] Connect independently verified payment-provider/chain evidence to settlement reconciliation and realized P&L.
- [ ] Add a controlled end-to-end test from opportunity discovery through delivery, quality review, and settlement evidence.
- [ ] Prepare deployment against the existing Gensyn2 service topology after read-only inventory and backup.

## Completed in current branch

- [x] Deterministic execution route readiness gate.
- [x] Stable execution plan digest computed from the actual ExecutionPlan.
- [x] Persistent plan-bound qualification event.
- [x] Proposal draft stores the approved plan digest in the commercial snapshot.
- [x] Owner approval rejects a changed or unbound proposal plan.
- [x] Order acceptance evidence and OrderHandoff carry the approved plan digest.
- [x] Workforce tasks persist the approved plan digest across restart.
- [x] Worker execution request/result carry the plan digest.
- [x] Task submission rejects a worker result whose digest differs from the task plan.
- [x] Quality-gate reports include the approved plan digest.
- [x] GitHub Actions run #505 passed Ruff and 252 tests (9 skipped) on code commit 777cd076.
- [x] Removed a non-runnable systemd template that referenced a missing Python module entrypoint.
