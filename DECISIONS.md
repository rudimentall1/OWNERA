# OWNERA Decisions

## 2026-11-29 — Integrate paid-work pipeline before inventing a parallel one

The existing commercial-evidence/paid-work branch contains the public discovery adapters, NEAR Agent Market lifecycle, CLI, evidence registry, and operational timers. Plan-binding work is being integrated into that branch instead of creating a competing commercial pipeline.

## 2026-11-29 — Preserve evidence-gate enforcement

The CommercialEvidenceGate remains part of PersistentCommercialEngine. Plan-bound proposal drafting must call the same CommercialEngine transition so accepted-evidence requirements are not bypassed.

## 2026-11-29 — Bind one execution plan across the delivery lifecycle

The digest is computed from a canonical ExecutionPlan object, not accepted as arbitrary caller metadata. The same digest is carried into qualification, proposal state, owner approval, customer order evidence, workforce tasks, worker execution requests/results, task submission events, and quality-gate reports. Mismatches fail closed. Legacy unbound workflows remain available for backward compatibility; new bound workflows must not silently fall back to unbound execution.

## 2026-11-29 — CLI is not a Main Agent daemon

The CLI provides bounded operator commands and scheduled marketplace workflows. It is not a long-running autonomous coordinator. Do not install a systemd unit that assumes the CLI itself is the Main Agent process.

## 2026-11-29 — CPU-only deployment target

Gensyn2 has no NVIDIA GPU detected. The base deployment uses Python 3.11+ and bounded Docker workers; GPU-dependent inference is optional and not a deployment prerequisite.

## 2026-11-29 — Keep NEAR-verified receipts separate from owner attestations

NEAR NEP-141 payouts are stored in a separate verification-level table and event aggregate. Owner-attested and NEAR-RPC-verified receipts cannot be mixed for one order. The verifier is not treated as marketplace payout verification until authoritative order evidence confirms the actual rail, token contract, recipient, amount, and decimals.

## 2026-11-29 — No direct production mutation

No server command is claimed or executed from this environment. Existing systemd services, Docker containers, databases, ports, and credentials must be inventoried on-host before production changes.

## 2026-11-29 — Verification honesty

A green CI run on an individual branch is not evidence that the combined integration branch passes. Production readiness and code readiness are reported separately.


## 2026-11-29 — Main Agent cycle is deterministic and safe by default

The MainAgentCycle orchestrates read-only discovery, marketplace synchronization, assignment polling, research capture, dossier generation, and dry-run bidding. It persists a report for every cycle and continues independent steps after a failure. Live bidding and prepared-delivery retry require separate explicit CLI flags; the scheduled service uses neither. Worker execution is not inferred from marketplace descriptions and requires a trusted execution spec.


## 2026-11-29 — Worker completion is determined outside the workload

A worker must not be able to forge its own success by writing a marker into its writable workspace. Docker exec is used for the task process so the Docker daemon returns the actual process exit status. The container remains isolated and alive only long enough for artifact collection; timeouts kill the container.

## 2026-11-29 — Marketplace execution requires current remote state and plan approval binding

The caller-provided assignment snapshot is not sufficient to authorize execution. The lifecycle re-reads the authenticated marketplace assignment immediately before start/dispatch and requires it to remain in_progress. AssignmentExecutionSpec also requires owner-approval metadata whose approved plan digest matches the worker request digest. These fields are audit evidence; the caller/planner that supplies them remains a trusted boundary and must be wired to the authenticated owner-approval workflow before autonomous dispatch.

## 2026-11-29 — Do not lose artifacts when inline delivery exceeds the Markdown limit

All artifacts are uploaded through the durable PREPARING outbox. If inline text would exceed the marketplace Markdown limit, the buyer-facing Markdown becomes a compact artifact manifest while the original content is uploaded as files.
