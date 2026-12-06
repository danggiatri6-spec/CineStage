# Director Execution Engine v1

## Purpose

The Director Execution Engine converts a compiled route-specific PromptPackage into a durable, auditable generation job. It is downstream of Director Plan compilation and upstream of provider-specific generation. Keyframe and complete-video routes remain independent.

## Safety and authorization boundary

- Compilation and preview never imply permission to generate.
- Job creation requires explicit authorization from the trusted application layer.
- Blocked plans, plans requiring director review, disabled routes, missing PromptPackages, unregistered providers and provider/model mismatches are rejected.
- The boolean authorization argument is an internal boundary, not production authentication. A future HTTP endpoint must bind a server-side authorization receipt to the exact plan hash, route and displayed cost.
- Production execution must resolve immutable DirectorIntent revisions from the trusted RevisionStore and verify effective approval/lock metadata.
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
