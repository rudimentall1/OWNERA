# OWNERA deployment on Ubuntu 22.04

## Verified target

- Ubuntu 22.04.5 LTS
- 16 vCPU AMD Ryzen 9 5950X
- 47 GiB RAM and 16 GiB swap
- 400 GB virtual disk; approximately 291 GB available at inventory time
- No NVIDIA GPU detected; base deployment must be CPU-only
- Docker installed
- System Python 3.10.12; OWNERA requires Python 3.11+
- Existing OWNERA and unrelated systemd services are already running

## Current deployment status

The package CLI and deterministic Main Agent cycle exist. The new ownera-main-agent.service is a bounded oneshot job launched by ownera-main-agent.timer; it is not a permanently running daemon. It performs discovery/reconciliation and dry-run bidding only. It does not execute workers, submit bids, or retry marketplace deliveries by default.

The near-market oneshot services use the unprivileged ownera account, strict filesystem protection, bounded CPU/memory/tasks, and a dedicated state directory. The bidding service has an ExecCondition and remains a no-op unless OWNERA_NEAR_BIDDING_ENABLED=true is explicitly present in its environment file. Their existence in Git does not prove that they are safe for the current Gensyn2 service topology; inspect each unit and environment file before enabling any timer.

## Deployment requirements

1. Read-only inventory of existing OWNERA unit files, environment files, working directories, database paths, ports, logs, and the current owner/group of every shared state directory.
2. Confirm whether an unprivileged ownera system user already exists. If not, create it only after confirming no existing service depends on a different account. Ensure the chosen existing database directory is writable by the service account without changing ownership of unrelated state.
3. Back up unit files, environment files, and databases before any production modification.
4. Use a Python 3.11+ isolated virtual environment; do not replace system Python.
5. Confirm the CLI's actual subcommands and required environment variables before enabling any timer.
6. Keep autonomous bidding disabled by default. Enabling it requires explicit owner configuration, bounded budgets, eligibility review, and verified worker capacity.
7. Build and test a separate long-running Main Agent/control-loop process before adding a service unit.
8. Keep Docker workers isolated, CPU/memory/time bounded, and without host credentials or Docker socket mounts.
9. Verify CI, service startup, health checks, restart recovery, and a complete non-financial acceptance workflow before production use.

## Operational constraints

- Never stop or overwrite existing services as part of an unverified deployment.
- Never put private keys, payment credentials, or API tokens in the repository.
- No production server startup has been performed or verified from this development environment.
