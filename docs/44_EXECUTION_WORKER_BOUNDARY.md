# Execution Worker Boundary

## Current implementation

- The existing SQLite JobStore remains the durable source of truth for execution jobs.
- `ExecutionBackend` is the worker-side contract: claim/advance one job and report health.
- `LocalExecutionBackend` delegates to the existing lease-aware `ExecutionService.run_one`.
- `ExecutionWorker` provides an independently hostable, gracefully stoppable polling loop.

The desktop MVP can run this worker in a separate process from FastAPI while using the
same durable job store. API handlers continue to create, inspect, and cancel jobs;
they do not perform provider submission/polling inline.

## Cloud migration boundary

A cloud deployment can implement `ExecutionBackend` with a queue consumer and remote
worker pool. It must preserve job idempotency, tenant/project scoping, lease fencing,
cancellation, attempt history, and durable status transitions. The worker must use
the same immutable job snapshot and registered provider capabilities.

This commit does not implement a remote queue, distributed database, cloud worker
autoscaling, or object storage. SQLite is suitable for the single-host desktop MVP;
multi-instance cloud operation requires a shared transactional store and a
cross-process lease/claim implementation before horizontal scaling.

## Operational requirements

- One worker identity per process.
- Stop is graceful between job ticks; in-flight provider calls retain existing lease
  heartbeat behavior.
- Health output identifies the active backend and its timing parameters.
- Worker loop is not started implicitly by importing the API application.
