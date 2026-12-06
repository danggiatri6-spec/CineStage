# Director Execution Engine v1

## Purpose

The Director Execution Engine converts a compiled route-specific PromptPackage into a durable, auditable generation job. It is downstream of Director Plan compilation and upstream of provider-specific generation. Keyframe and complete-video routes remain independent.

## Safety and authorization boundary

- Compilation and preview never imply permission to generate.
- Job creation requires an explicit `user_authorized=True` signal from the trusted application layer.
- The service rejects blocked plans, plans requiring director review, disabled routes, missing PromptPackages, unregistered providers and provider/model mismatches.
- This boolean is an internal service boundary, not a production authentication mechanism. A future HTTP endpoint must obtain confirmation from authenticated server-side session state and bind it to the exact plan hash, route and displayed cost estimate.
- Before production job creation, the application must load the immutable DirectorIntent revision from RevisionStore and verify effective approval/lock metadata. Do not trust status supplied in a request body.
- No credentials, access tokens or provider secrets may be persisted in job snapshots.

## Job lifecycle

```text
queued -> running -> succeeded
                  -> queued (retryable failure)
                  -> failed (attempts exhausted)
queued -> cancelled
needs_review -> cancelled
```

A worker claim is an atomic SQLite transaction. Each claim creates a numbered attempt and a lease. Expired running leases can be reclaimed after worker failure. Only the current lease owner can finish an attempt. Retries are delayed and bounded by `max_attempts`.

## Persistence

The SQLite store persists:
- Unique idempotency key and canonical input snapshot.
- SHA-256 fingerprint of the exact execution input.
- Route, provider/model identity, lifecycle status, timestamps and retry metadata.
- Lease owner/expiry, provider job ID, output, error and estimated/actual cost.
- Per-attempt start/finish, provider ID, status, output, error and cost.
- Append-only lifecycle event records.

Reusing an idempotency key with a different input hash or provider/route identity raises a conflict. Job input snapshots are never updated by the store after creation.

## Provider adapter contract

`GenerationProvider` defines:
- `submit(route, prompt_package, idempotency_key)`
- `poll(provider_job_id)`
- `cancel(provider_job_id)`

Real adapters must make submit idempotent, normalize provider states, report actual costs when available, and never silently alter hard director constraints. The mock adapter is deterministic and performs no network calls.

## Current scope and known follow-up

v1 includes the persistent store, guarded state transitions, lease claims, retry history, provider protocol, mock adapter and authorization-gated service. It intentionally does not expose an HTTP job endpoint or register a paid provider.

Next required work before production generation:
1. Trusted RevisionStore lookup and effective approval/lock verification.
2. Durable user authorization receipts bound to actor, plan hash, route, provider/model and cost estimate.
3. Worker polling semantics for long-running remote jobs, lease heartbeat and graceful cancellation.
4. Real provider adapters, secret management, budget reservation and reconciliation.
5. API authentication, project/tenant isolation, rate limits and audit export.
6. Integration tests against provider simulators and crash/restart recovery.
