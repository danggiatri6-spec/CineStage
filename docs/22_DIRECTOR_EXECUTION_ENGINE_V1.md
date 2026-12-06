# Director Execution Engine v1

## Purpose

The Director Execution Engine converts a compiled route-specific PromptPackage into a durable, auditable generation job. It is downstream of Director Plan compilation and upstream of provider-specific generation. Keyframe and complete-video routes remain independent.

## Safety and authorization boundary

- Compilation and preview never imply permission to generate.
- Compilation and preview never imply permission to generate.
- The legacy boolean-only `create_job(..., user_authorized=True)` path is disabled.
- `issue_authorization` resolves the revision from the trusted RevisionStore, verifies the immutable content hash and requires effective status `approved` or `locked`.
- The short-lived, opaque receipt is bound to user ID, revision ID/hash, complete execution-plan hash, route, provider/model and estimated cost.
- `create_authorized_job` repeats trusted revision and plan checks immediately before job creation.
- Receipt consumption and job insertion share one SQLite `BEGIN IMMEDIATE` transaction; failures roll back both.
- Receipts are one-time. Exact idempotent replay returns only the job created by that receipt, and identity/binding checks happen before replay handling.
- Blocked plans, plans requiring director review, disabled routes, missing PromptPackages, unregistered providers and provider/model mismatches are rejected.
- This is a service-layer authorization primitive, not a substitute for authenticated user identity, project/tenant authorization, CSRF protection or secure API deployment.
- Provider credentials must never enter job snapshots, logs or client-side code.

## Scorpio AI provider reservation

The provider ID `scorpio_ai` and adapter boundary are reserved in `execution/scorpio_ai.py`. Configuration is environment-driven and disabled by default:

- `CINESTAGE_SCORPIO_AI_ENABLED=false`
- `SCORPIO_AI_API_BASE_URL`
- `SCORPIO_AI_API_KEY`
- `SCORPIO_AI_MODEL_ID`
- `SCORPIO_AI_TIMEOUT_SECONDS=60`

No vendor endpoint or wire format is assumed. The official API contract is still required to implement `ScorpioAITransport`. When enabled without a complete transport, the adapter fails closed before sending any request. The stable provider ID allows future model configuration and routing without changing Director Core.

## Job lifecycle and persistence

The SQLite store persists canonical input snapshots and SHA-256 fingerprints, idempotency keys, route/provider/model identity, lifecycle timestamps, retry metadata, leases, provider IDs, outputs, errors, estimated/actual costs, per-attempt records and append-only lifecycle events.

Worker claims are atomic. Each claim creates an attempt and lease. Expired running leases can be reclaimed. Only the current lease owner can finish an attempt. Retries are delayed and bounded by `max_attempts`.

## Provider adapter contract

`GenerationProvider` defines submit/poll/cancel. Real adapters must make submit idempotent, normalize provider states, report actual costs where available, and never silently alter hard director constraints. The mock adapter performs no network calls.

## Production follow-up

1. Trusted RevisionStore lookup and effective approval/lock verification.
2. Durable user authorization receipts bound to actor, plan hash, route, provider/model and cost estimate.
3. Worker polling semantics for long-running remote jobs, lease heartbeat and graceful cancellation.
4. Implement Scorpio AI transport only after obtaining official API docs or a verified request/response example.
5. Provider secret management, budget reservation and cost reconciliation.
6. API authentication, project/tenant isolation, rate limits, crash/restart and provider contract tests.


## Remote polling and generation-attempt semantics

The queue distinguishes a generation attempt from remote-provider polling. A successful submit persists the provider job ID against the active attempt. A provider response of `queued` or `running`, and a transient polling transport error, schedules `next_poll_at` and releases the worker lease without finishing or incrementing the generation attempt. A later worker claims the same running job and polls the same provider job ID.

Only a terminal provider failure (or a submit failure before a provider job ID is persisted) finishes a generation attempt and consumes the retry budget. Poll lease expiry is recoverable: if a provider job ID exists, the next worker resumes polling the same remote job; if submission was not persisted, the next worker safely retries submit with the same idempotency key. Attempts abandoned before a provider ID is recorded are marked `interrupted`.

The SQLite store enables WAL for file-backed databases and migrates existing databases by adding `next_poll_at`. This remains a single-host SQLite queue; multi-host workers should use PostgreSQL with equivalent row-locking/claim semantics.


## Lease heartbeat and coordinated cancellation

`ExecutionService.run_one` now starts a background `LeaseHeartbeat` around synchronous provider `submit` and `poll` calls. It renews the current lease every one-third of the configured lease duration, so a slow provider response does not allow another worker to reclaim the same job while the first worker is still active. The heartbeat uses independent store transactions and stops when the provider call returns. A renewal error is retained by the guard; the store remains authoritative and rejects stale-owner state transitions. Heartbeats are accepted only from the current lease owner and are rejected after cancellation has been requested.

Cancellation is a two-phase operation: persist `cancel_requested` first, call the provider's cancellation adapter when a remote provider job exists, then finalize the local job as cancelled and close the active attempt. A concurrent worker completion is rejected after the cancellation request wins the database transaction. Provider cancellation errors are retained on the terminal job for operator visibility; local cancellation does not claim that a provider successfully stopped when its adapter returned an error.

The queue schema migrates `next_poll_at` and `cancel_requested` before creating the claim index, so older SQLite databases can be upgraded safely.
