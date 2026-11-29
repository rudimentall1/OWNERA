# OWNERA Decisions

## 2026-11-29 — Preserve legacy commercial API while adding plan binding

The existing CommercialEngine and PersistentCommercialEngine APIs are used by current tests and services. Plan binding is additive: existing unbound records remain readable, while new plan-bound transitions require an actual ExecutionPlan and preserve its digest through proposal drafting and owner approval.

## 2026-11-29 — Bind one execution plan across the delivery lifecycle

The digest is computed from the canonical ExecutionPlan object, not accepted as arbitrary caller-supplied metadata. The same digest is carried into proposal state, owner approval events, customer order evidence, workforce tasks, worker execution requests/results, task submission events, and quality-gate reports. A changed digest fails closed. Legacy unbound workflows remain supported for backward compatibility; new bound workflows must not silently fall back to unbound execution.

## 2026-11-29 — CPU-only deployment target

The target host has no NVIDIA GPU. The deployment contract uses Python 3.11+ and bounded Docker workers; GPU-dependent inference is not part of the base service.

## 2026-11-29 — No direct production mutation

No server command is claimed or executed from this environment. Existing systemd services, Docker containers, databases, ports, and credentials must be inventoried on-host before any production change.

## 2026-11-29 — No placeholder production service

A systemd unit referencing `python -m ownera` is invalid until a package entrypoint exists. The non-runnable unit was removed. Deployment remains blocked until a real application process, health check, and shutdown/recovery behavior are implemented and tested.

## 2026-11-29 — Verification honesty

A GitHub check conclusion is not treated as a passing test without a successful result. Production readiness and code readiness are reported separately.
