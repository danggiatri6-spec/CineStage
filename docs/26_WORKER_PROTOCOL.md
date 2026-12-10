# Worker Protocol and Lease Semantics

## Purpose
The Worker Protocol separates generation scheduling from execution capacity. A worker advertises supported targets (image, video, native_animation), claims compatible work, renews its lease, and reports a result only while it owns the current lease. This is provider-neutral and does not implement model APIs, rendering, GPU scheduling, or UI.

## Lifecycle
1. Register a stable worker ID and one or more target capabilities.
2. Send worker heartbeats while the process is alive.
3. Enqueue a task with a unique ID, target, immutable payload snapshot, and maximum attempt count.
4. Atomically claim the oldest compatible queued task; increment attempts and assign a lease token and expiry.
5. Renew the lease before expiry while work is active.
6. Complete or fail only with the matching worker ID and lease token.
7. Periodically reap expired leases. Requeue below the attempt limit; otherwise mark failed.

## Delivery guarantee and fencing
Execution is at-least-once, not exactly-once. A worker may finish after its lease expires and another worker has reclaimed the task. The stale worker cannot commit because its lease token no longer matches. External side effects, especially provider submission, also require a stable provider idempotency key. Never expose lease tokens in user-facing UI or ordinary telemetry.

## Store contract
The coordinator store contract requires enqueue, claimNext, heartbeatLease, finish, reapExpired, get, and cancelTask. Enqueue must be idempotent for an identical immutable task snapshot and reject changed content under an existing task ID. Every mutation must verify task state, worker ID, lease token, and expiry in the same transaction as the write. claimNext must select and lease atomically across competing workers.

## Desktop versus cloud
- InMemoryWorkerLeaseStore is for tests and a single-process desktop prototype only; it loses state on restart and is not safe across processes.
- A desktop persistent adapter can use SQLite transactions and conditional updates.
- Cloud deployments need a transactional shared database (for example PostgreSQL), atomic claim semantics (commonly row locking such as FOR UPDATE SKIP LOCKED), and indexed lease-expiry scans.
- The existing JSON job store is not a worker queue and must not be shared by multiple workers.

## Production gaps
Persist worker heartbeats if discovery must survive restarts; use database time or bounded clock-skew handling; add fairness, quotas, cancellation propagation, progress events, dead-letter inspection, metrics, worker draining, payload encryption, and retention policies. Link generation jobs and execution leases by stable IDs without collapsing their state machines. Implement provider transports only against verified official API contracts.

## Generation Orchestrator integration

`WorkerQueueTransport` implements the existing GenerationOrchestrator transport `submit()` contract. It snapshots the compiled payload, target, model profile/version, idempotency key, and asset-version pins into a worker task. The orchestrator records the returned worker task identifier as its provider job ID.

Each submission attempt uses a distinct queue task ID (`<generation-job-id>:attempt:<n>`) so a retry does not collide with the prior failed worker task. The stable generation job ID and idempotency key remain in the payload for tracing and downstream provider idempotency.

This adapter only dispatches work to the worker queue. A worker must still execute the appropriate model/provider adapter and report status through the orchestration boundary. It does not claim that model rendering is implemented.

## Result bridge and idempotent enqueue

`WorkerResultBridge` connects a committed worker result back to `GenerationOrchestrator`. A worker first completes/fails its task through the coordinator using the current lease token; the bridge then validates the generation job ID, provider task ID, and attempt number before recording succeeded/failed on the generation job. Retryable failures remain failed until the orchestration retry policy explicitly schedules another attempt.

Worker task IDs are stable per generation attempt. Enqueueing the same ID with the same immutable target/payload/attempt budget returns the existing task; reusing that ID with different immutable input fails with `TASK_ID_CONFLICT`. This makes an ambiguous repeat of the same dispatch safe without allowing payload replacement.

The queue commit and orchestrator status write are two separate persistence operations, not a distributed transaction. If the second write fails, call bridge `reconcile(taskId)` to apply the already-committed terminal result. Production deployments should persist a result-outbox/reconciliation record and run a repair loop; do not claim exactly-once execution.

Cancellation through WorkerQueueTransport now invalidates queued or leased worker tasks and removes their lease so a late worker cannot commit. Production stores must implement this operation transactionally; the in-memory store is only a reference implementation.

## Provider execution runtime

`GenerationWorkerRuntime` is the worker-side execution loop. It heartbeats the worker, claims one compatible task, dispatches by target (`image`, `video`, or `native_animation`) to an injected provider adapter, then commits the output through `WorkerResultBridge`. A provider adapter implements:

```js
{
  async generate({ task, idempotencyKey }) {
    // Call the provider's documented API; return a durable output descriptor.
    return { media_uri: "object-storage://...", content_type: "video/mp4" };
  }
}
```

The runtime does not embed API keys, endpoints, provider-specific request fields, polling rules, or undocumented model limits. Those belong in separately versioned provider adapters and secure deployment configuration. Provider output must be durable and addressable; raw in-memory media buffers should be uploaded by the adapter before returning. The runtime currently executes one task per call and renews the worker heartbeat plus task lease while a provider call is in flight. A long-running worker service must loop, handle shutdown/cancellation, and reconcile ambiguous provider outcomes using provider-side idempotency. If lease renewal fails, the runtime refuses to commit a late result; the lease reaper owns recovery.
