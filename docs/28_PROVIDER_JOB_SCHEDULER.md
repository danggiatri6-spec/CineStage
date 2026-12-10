# Provider Job Scheduler

## Purpose

The LTX adapter exposes `submit()`, one-shot `poll()`, and `persistResult()`. This coordinator models the durable work between those calls so generation workers do not need to wait for a remote render to finish.

## Lifecycle

```text
submit worker
  -> provider accepts request
  -> persist provider_job_id + immutable task snapshot
  -> poll_queued
poll scheduler
  -> poll_leased
  -> pending/processing: schedule next poll, release lease
  -> completed: persist_queued, release lease
result worker
  -> persist_leased
  -> durable media output
  -> succeeded
```

The `ProviderJobCoordinator` currently implements this state machine with `InMemoryProviderJobStore` as a deterministic reference/test store. It provides due-time scheduling, phase-specific leases, fencing tokens, retries via rescheduling, and expired-lease recovery. It does not call the LTX API itself; workers call the corresponding provider methods.

## Example integration

- Submit worker calls `ltx.submit({ task, idempotencyKey, signal })`.
- After the provider ID has been durably stored by the LTX job store, it calls `recordSubmitted({ jobId, taskId, provider: "ltx", providerJobId, task })` and exits.
- Poll worker claims `claimDue({ workerId, phases: ["poll"] })`, calls `ltx.poll({ task, providerJobId })`, then calls `scheduleNextPoll(...)` for pending status or `enqueuePersistence(...)` for completion.
- Result worker claims `claimDue({ workerId, phases: ["persist"] })`, calls `ltx.persistResult(...)`, then `completePersistence(...)`.

Always pass the returned lease token to the matching transition. A stale worker cannot update a phase after its lease expires or is replaced.

## Persistence and deployment boundary

The included `InMemoryProviderJobStore` is **not durable** and is not suitable for PC restart recovery or multiple workers. This first scheduler increment defines and tests the state machine, not a production database.

Before production:
- Desktop: implement a SQLite-backed store with transactional claim/update, due-time index, and lease fencing. A JSON file store is only acceptable for a single-process prototype and must not be used for concurrent workers.
- Cloud: implement PostgreSQL transactions, a unique provider job key, indexed `next_run_at`, and atomic due-job claims (for example `FOR UPDATE SKIP LOCKED`).
- Persist provider task snapshots and output descriptors, never credentials or short-lived signed URLs as permanent asset references.
- Add an outbox/reconciler for the boundary between the LTX job store and scheduler store. The two stores are not a distributed transaction; recovery must be idempotent.
- Add bounded retry policy, provider-specific poll backoff, deadlines, cancellation, metrics, and operational visibility.

## Current limitations

The existing `GenerationWorkerRuntime` still invokes `generate()` for compatibility, which polls within one worker lease. The new coordinator is not yet wired into that runtime or the main GenerationOrchestrator. No real LTX credentials or media generation were used to validate this state machine. CI must pass before this increment is considered verified.
