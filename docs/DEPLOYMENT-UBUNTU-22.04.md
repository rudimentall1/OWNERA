# OWNERA deployment on Ubuntu 22.04

## Verified target

- Ubuntu 22.04.5 LTS
- 16 vCPU AMD Ryzen 9 5950X
- 47 GiB RAM and 16 GiB swap
- 400 GB virtual disk; approximately 291 GB available at inventory time
- No NVIDIA GPU detected; base deployment must be CPU-only
- Docker is installed
- System Python is 3.10.12; OWNERA requires Python 3.11+
- Existing OWNERA and unrelated systemd services are already running

## Current deployment status

**Not deployable as a standalone service yet.**

The repository currently has no ownera/__main__.py, CLI entrypoint, or production commercial control-loop process. A systemd unit using python -m ownera would fail at startup. The earlier placeholder unit was removed rather than preserving a broken deployment instruction.

Do not install or enable a new OWNERA systemd service until a real application entrypoint exists and its startup/shutdown behavior is covered by tests.

## Required deployment work

1. Inspect the existing Gensyn2 OWNERA unit files, environment files, working directories, database paths, ports, and logs before changing anything.
2. Build and test a real process entrypoint for the application service.
3. Use a dedicated Python 3.11+ virtual environment; do not replace system Python.
4. Reuse the existing database and service topology where appropriate. Do not create a second production database or duplicate daemon without an explicit migration plan.
5. Keep Docker workers isolated, CPU/memory/time bounded, and without host credentials or Docker socket mounts.
6. Bind administrative APIs only to loopback or an approved private interface.
7. Back up existing configuration and state before any production change.
8. Verify CI, service startup, health checks, restart recovery, and a complete non-financial acceptance workflow before enabling production operations.

## Operational constraints

- Never stop or overwrite existing services as part of an unverified deployment.
- Never put private keys, payment credentials, or API tokens in the repository.
- No production server startup has been performed or verified from this development environment.
