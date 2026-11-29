# OWNERA Project Context

## Current branch

`feature/complete-commercial-loop` is an implementation branch from `main`. It contains deterministic execution-readiness checks, execution-plan digests, persistent plan-bound assessment events, generic lifecycle plan-binding helpers, and an Ubuntu 22.04 CPU-only deployment contract.

## Verified boundaries

- Owner approval remains mandatory for commercial proposal transitions.
- Worker/runtime availability and capability checks fail closed.
- Settlement remains owner-attested unless an independent provider adapter is used.
- No production server startup has been verified from this environment.
- GitHub Actions is the authoritative remote verification environment; local command execution is unavailable in this session.

## Server target

The target host is Ubuntu 22.04.5 LTS with 16 vCPU, 47 GiB RAM, 16 GiB swap, Docker, no NVIDIA GPU, and Python 3.10 as the system interpreter. OWNERA must use Python 3.11+ in an isolated venv and must not replace unrelated services or occupy ports without an inventory and explicit configuration.

## Current blockers

1. The branch CI job is failing, and the connected GitHub read API exposes check metadata but not step logs.
2. The existing branch changes are not yet merged.
3. No SSH execution or production startup verification is available.
4. The commercial daemon and external payment verification remain incomplete; deployment files are contracts, not proof of deployment.
