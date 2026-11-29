# OWNERA Project Context

## Current branch

`feature/complete-commercial-loop` is an implementation branch from `main`. PR #8 remains open as a draft and is not merged.

The branch now contains deterministic execution readiness and a plan-bound commercial/workforce path:
- qualification derives a digest from an actual ExecutionPlan;
- proposal drafts persist the digest in the commercial snapshot;
- owner approval checks the same digest;
- customer order acceptance evidence carries the digest;
- workforce tasks persist the digest;
- worker execution requests/results carry the digest;
- task submission rejects a result with a different digest;
- quality-gate reports preserve the digest.

Legacy, unbound APIs remain available for existing records and tests. The new plan-bound APIs are additive.

## Verification

Last verified code commit: `777cd0760763374995003212573d756d026df791`.

GitHub Actions run #505:
- Ruff: passed.
- Pytest: 252 passed, 9 skipped.
- The latest subsequent commits only removed an invalid systemd template and corrected deployment documentation; those documentation/deletion-only commits have not had a new CI run yet.

Local repository execution is unavailable in this session. Do not claim local test execution.

## Verified boundaries

- Owner approval remains mandatory for commercial proposal transitions.
- Worker/runtime availability and capability checks fail closed.
- Plan digest mismatches fail closed between qualification, proposal, approval, task execution, and submission.
- Settlement remains owner-attested unless an independent provider adapter is used.
- No production server startup has been verified from this environment.

## Server target

The target host is Ubuntu 22.04.5 LTS with 16 vCPU, 47 GiB RAM, 16 GiB swap, Docker, no NVIDIA GPU, and Python 3.10 as the system interpreter. OWNERA must use Python 3.11+ in an isolated venv and must not replace unrelated services or occupy ports without an inventory and explicit configuration.

## Current blockers

1. The repository still lacks a runnable top-level application entrypoint and production commercial control-loop process.
2. External marketplace acquisition, outbound proposal submission, and independently verified payment settlement are not yet integrated end-to-end.
3. No SSH execution or production startup verification is available.
4. Existing Gensyn2 OWNERA services must be inventoried before any deployment or migration.
