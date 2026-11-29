# OWNERA Project Context

## Current integration branch

`feat/commercial-evidence-registry` contains the evidence-backed paid-work and NEAR Agent Market implementation, public opportunity-source adapters, the CLI, and the plan-bound commercial/workforce changes now being integrated.

PR #5 is the integration PR. PR #8 remains a separate draft branch; its plan-binding work has been ported into this branch and must not be merged independently without reconciling duplicate changes.

## Implemented capabilities in this branch

- Read-only Immunefi and OpenRadar public-source discovery with evidence capture.
- Paid-work intake, conservative economic assessment, proposal drafting, and owner-review boundaries.
- NEAR Agent Market sync, assignment lifecycle, research dossier, bounded bid cycle, delivery outbox, and retry workflow.
- CLI entrypoint for operational commands.
- Deterministic execution readiness and canonical execution-plan digest.
- Persistent plan-bound qualification, proposal drafting, and owner approval.
- Digest carried through customer acceptance evidence, workforce tasks, worker execution requests/results, task submission, and quality-gate reports.
- Worker submission rejects a result whose plan digest differs from the approved task plan.
- Existing owner evidence gate remains active for proposal drafting when configured.

## Verification

The standalone paid-work branch passed GitHub Actions run #510 before plan-binding integration:
- Ruff passed.
- Pytest: 340 passed, 9 skipped.

The separate plan-binding branch passed run #505:
- Ruff passed.
- Pytest: 252 passed, 9 skipped.

**The combined branch has not yet been tested after integration.** These independent green runs are not evidence that the combined branch is green.

## Server target

Gensyn2 is Ubuntu 22.04.5 LTS, 16 vCPU AMD Ryzen 9 5950X, 47 GiB RAM, 16 GiB swap, Docker installed, no NVIDIA GPU detected, and system Python 3.10.12. OWNERA requires Python 3.11+ in an isolated venv. Existing OWNERA and unrelated services are already running.

## Current blockers

1. Combined integration needs a fresh full CI run and any resulting failures fixed.
2. The scheduled Main Agent cycle exists, but a trusted planner/spec provider and automatic worker dispatch are not yet integrated. It deliberately does not execute assignments.
3. Real marketplace bidding is fail-closed by default and must remain disabled until owner configuration, budget, terms, and worker readiness are verified.
4. The NEAR verifier/ledger path exists, but actual marketplace payout-rail mapping and realized P&L reconciliation remain incomplete.
5. No production server startup has been verified; existing services and data must be inventoried before deployment.
