# OWNERA deployment on Ubuntu 22.04

## Target

- Ubuntu 22.04 LTS
- Python 3.11 or newer in an isolated virtual environment
- CPU-only worker runtime
- Docker available for isolated workers
- SQLite state under `/var/lib/ownera`
- configuration under `/etc/ownera`

## Safety

Do not stop or replace existing OWNERA services until their unit files, environment files, ports, databases, and logs have been backed up and reviewed. The deployment must use a dedicated `ownera` user and a dedicated systemd unit. No private keys or payment credentials belong in the repository.

## Installation contract

```bash
sudo apt-get update
sudo apt-get install -y python3.11 python3.11-venv python3.11-dev docker.io
sudo useradd --system --home /var/lib/ownera --shell /usr/sbin/nologin ownera || true
sudo install -d -o ownera -g ownera /opt/ownera /var/lib/ownera /etc/ownera
python3.11 -m venv /opt/ownera/.venv
/opt/ownera/.venv/bin/python -m pip install --upgrade pip
/opt/ownera/.venv/bin/pip install -e '.[dev]'
```

## Verification

Run `ruff check .` and `pytest -q` before enabling systemd. Verify the actual CI result for the deployed commit. Server startup is not verified by this document; it requires access to the target host.

## Operational constraints

Bind control APIs to loopback or an explicitly approved private interface. Do not expose SQLite, Docker, worker runtime, or admin endpoints publicly. Use systemd hardening, bounded CPU/memory/timeouts, journald logs, and explicit database backups.
