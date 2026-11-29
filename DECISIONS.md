# OWNERA Decisions

## 2026-11-29 — Preserve legacy commercial API while adding plan binding

The existing `CommercialEngine` and `PersistentCommercialEngine.assess()` APIs are used by the current test suite and existing services. Plan binding is introduced through additive APIs and event payloads instead of silently changing old constructors or making historical records unverifiable.

## 2026-11-29 — CPU-only deployment target

The target host has no NVIDIA GPU. The deployment contract uses Python 3.11+ and bounded Docker workers; GPU-dependent inference is not part of the base service.

## 2026-11-29 — No direct production mutation

No server command is claimed or executed from this environment. Existing systemd services, Docker containers, databases, ports, and credentials must be inventoried on-host before any production change.

## 2026-11-29 — Verification honesty

A GitHub check conclusion is not treated as a passing test without a successful result. Production readiness and code readiness are reported separately.
