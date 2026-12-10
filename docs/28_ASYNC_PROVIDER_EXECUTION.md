# Asynchronous Provider Execution State Machine

## Status

Architecture decision for the next Prompt Engine implementation slice. This document describes required behavior; it does not claim the current Worker runtime already implements it.

## Problem

`GenerationWorkerRuntime.executeNext()` currently holds one queue lease while `provider.generate()` performs submission, polling, and output persistence. The LTX adapter follows that shape. A video generation can therefore occupy a worker lease for minutes. A process restart after provider submission but before the adapter returns loses the provider job ID from the worker task, even though the provider may continue generating and billing.

## Required state model

Keep the generation-job state machine separate from the provider-execution state machine.

```text
queued
  -> submitting
  -> submitted(provider, endpoint, provider_job_id, idempotency_key)
  -> polling
  -> downloading
  -> completed(output_uri, checksum, content_type)

submitting -> submission_unknown (network outcome ambiguous)
polling -> polling_retry_wait -> polling
any nonterminal state -> failed | cancel_requested
cancel_requested -> cancelled (only when remote cancellation is confirmed or no remote job exists)
```

The queue lease protects one short transition, not the entire remote generation. Submit and poll/download are separate work items. Poll scheduling must honor the provider's documented minimum interval and use bounded backoff for transient failures.

## Durable execution record

Persist at least:

- `execution_id`, `generation_job_id`, `attempt_number`, and immutable input fingerprint.
- provider name, model/version, endpoint/operation, provider job ID, and exact idempotency key.
- request fingerprint and submission timestamp.
- provider status, next poll time, last poll time, poll attempt count, and last retryable error.
- cancellation requested timestamp and remote cancellation outcome.
- output URL only in protected transient storage if required; prefer persisting the result immediately to the media store and retaining only durable URI, checksum, MIME type, size, and metadata.
- created/updated timestamps, lease owner, lease expiry, and monotonically increasing fencing version.

Never put provider credentials or signed output URLs in ordinary logs, user-visible events, or unencrypted task payloads.

## Submission and recovery rules

1. Derive one stable provider idempotency key per logical provider submission and persist it before making the HTTP request.
2. On a definite successful response, persist the provider job ID and endpoint before scheduling the first poll.
3. If the submit request times out or the connection drops after sending, mark the outcome `submission_unknown`; retry only with the exact same idempotency key. Never mint a new key merely because the worker process restarted.
4. If the provider supports lookup by idempotency key, reconcile before resubmitting. If it does not, preserve the ambiguous state for an explicit recovery policy rather than silently creating a second paid job.
5. Polling is independently retryable. A poll timeout must not trigger a new generation submission.
6. When the provider reports completion, persist/download the output immediately. Signed result URLs may expire.
7. A worker may commit state only with the current lease token/fencing version. Stale workers must not overwrite newer provider status or output.

## Cancellation semantics

Local cancellation and remote cancellation are different facts. A local abort signal only stops this process from polling or downloading; it does not prove that a provider stopped generation. Implement remote cancellation only after a provider's official API contract documents the endpoint and terminal semantics. If no supported remote cancellation operation is available, expose `cancel_requested` / `remote_stop_unconfirmed` rather than claiming that generation was stopped. Late provider completion must be recorded and reconciled without reviving a user-cancelled generation job.

## Scheduling and storage

- Current implementation: `JsonFileLtxJobStore` persists the LTX provider-job ID in a JSON file for a single-process desktop prototype. It is not SQLite, does not provide cross-process locking, and must not be shared by multiple worker processes. The provider currently defaults to `InMemoryLtxJobStore`; callers must explicitly inject `JsonFileLtxJobStore` to obtain restart persistence.
- Desktop production target: SQLite-backed execution records and atomic conditional updates; do not rely on in-memory maps for restart recovery.
- Cloud: shared transactional database, atomic claim (e.g. row locks / skip-locked), database timestamps, lease heartbeats, fencing, and indexed `next_poll_at` / `lease_expires_at`.
- A polling scheduler claims only due records and releases the lease after one provider status request.
- Use an outbox/reconciliation loop between provider execution records, worker queue tasks, and GenerationOrchestrator. These are separate writes; do not claim a distributed exactly-once transaction.
- Keep provider-specific request/response parsing inside versioned provider adapters. The scheduler consumes a provider-neutral submit/status/result contract.

## Acceptance tests

1. Crash immediately after provider accepts submission but before worker receives the response; recovery reuses the exact idempotency key and does not create a second provider job where the provider guarantees idempotency.
2. Crash after provider job ID is persisted; restart resumes polling that exact job without another POST.
3. Polling transient errors retry without resubmission.
4. Expired lease plus stale worker response cannot overwrite a newer fenced update.
5. A long-running provider job does not hold a worker lease between poll intervals.
6. Result URL is copied to durable storage before expiry; checksum and content type are verified.
7. Local cancellation does not falsely report remote cancellation; provider-specific cancellation is tested only when officially documented.
8. Desktop SQLite restart recovery and concurrent claim tests pass; cloud store contract tests cover atomic claims and fencing.

## Current implementation boundary

The current `GenerationWorkerRuntime` and `LtxVideoProvider.generate()` still use the single-call submit/poll/download path. The LTX provider can resume a persisted provider job when a durable job store is explicitly injected, but its default is in-memory and the polling loop still holds the worker lease. `JsonFileLtxJobStore` is single-process JSON persistence, not a transactional multi-worker queue. The current `InMemoryWorkerLeaseStore` is test-only and is not restart durable. Separate submit/poll/download scheduling, SQLite worker leases, and cloud transactional storage remain unimplemented. Do not describe long-running provider jobs as production-recoverable yet.


## Result persistence binding hardening

Before downloading a completed provider URL, the LTX adapter now re-reads the durable task-scoped provider-job record and verifies all three bindings: the exact provider job ID, the immutable compiled payload fingerprint, and the expected text-to-video/image-to-video endpoint. A caller cannot pass an arbitrary provider job ID and attach its output URL to another CineStage task. The guard runs before the output store is invoked.

The staged lifecycle test now performs a real submit stage before polling, matching the production contract. A regression test asserts that an unbound provider job is rejected without downloading any bytes.

This does not yet solve the larger scheduling boundary: GenerationWorkerRuntime still invokes the compatibility generate() method for LTX, so the staged methods are not yet wired to short-lived queue leases and durable delayed poll tasks. Cloud deployment still needs a transactional shared job/queue store and scheduler.
