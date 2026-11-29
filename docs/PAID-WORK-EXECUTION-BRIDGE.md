# NEAR Agent Market to isolated worker execution

`ownera.near_market_dispatch` connects a **trusted, already-started** marketplace assignment to the existing persistent workforce, Docker worker runtime, content-addressed artifact registry, and local workforce submission.

## Contract and safety gates

- The marketplace assignment must report `started` or `in_progress`. This module does not start marketplace assignments.
- A trusted planner must provide an explicit `AssignmentExecutionSpec`: bounded command, requested artifact paths, required capabilities, acceptance criteria, budget, and summary. Marketplace title/description text is never interpreted as a shell command.
- The task ID is deterministic from the assignment ID. The worker must be registered with the exact expected profile.
- Existing assignments receive a durable execution claim in `near_market_execution_claims`. A second attempt is rejected. A claim left `RUNNING` after a crash requires reconciliation; it is not automatically retried because execution may have side effects.
- `WorkerExecutionService` validates the workforce state, budget, exit status, task identity, requested artifacts, and execution-plan digest before recording SHA-256 artifact references and moving the local task to `READY_FOR_REVIEW`. A plan-bound task requires the request and runtime result to carry the exact same digest; the persistent workforce submission rejects a mismatch.
- The plan digest is carried into task snapshots, worker requests/results, submission events, and Quality Gate reports. This is an integrity correlation across the application boundary; it is not cryptographic proof that a compromised worker executed the intended semantic steps.
- Actual cost is supplied by the trusted caller. Until runtime metering is connected, it must not be represented as measured spend.

## Explicitly not implemented

The dispatch module itself does not call marketplace start or submit endpoints. The separate `ownera.near_market_lifecycle` adapter implements the documented start, file-upload, assignment-status, and submit calls. Automatic trusted planning, dispatch orchestration, independent reviewer execution, and payout reconciliation are not yet connected to the assignment polling service. The authenticated all-statuses assignment feed returned zero assignments on 2026-11-01; no live start or submit has been performed.

## Verification

The dispatch path is covered by unit tests and was exercised on the server with the pinned `python:3.12-slim` image. The local smoke test created one artifact inside Docker, registered its SHA-256 digest, and submitted the local workforce task for review. This was a local test, not a marketplace order, delivery, or payment.


## Execution authority and runtime completion

A marketplace assignment snapshot is treated as untrusted/stale input. Immediately before execution, OWNERA re-reads the authenticated assignment feed and requires the remote status to remain `in_progress`. The execution spec must carry owner-approval metadata bound to the exact lowercase SHA-256 execution-plan digest; the worker request and runtime result must preserve that digest.

The approval metadata is an audit binding, not a cryptographic signature. The code path that constructs the spec must be the authenticated owner-approval boundary. MainAgentCycle does not yet create or dispatch these specs automatically.

The Docker worker uses a long-lived isolated container only as a workspace. The task itself runs through `docker exec`, and the Docker daemon's process exit status determines success. A file written by the untrusted workload can no longer forge the completion status. Timeouts kill the container before cleanup.

All task artifacts are durably stored before delivery. If inline Markdown would exceed the marketplace limit, the outbox stores a compact manifest and the original artifacts are uploaded as files, so retry does not require rerunning the worker.
