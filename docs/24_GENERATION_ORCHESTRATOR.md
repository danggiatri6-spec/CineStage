# Generation Orchestrator Contract

## Purpose
The Generation Orchestrator turns a compiled image, video, or native-animation payload into a provider-neutral job record. It owns deterministic job identity, idempotency, validation gates, state transitions, immutable input fingerprints, asset-version pins, retry policy, and an auditable event trail.

## Lifecycle
`queued → validating → ready → submitted → running → succeeded | failed | cancelled`

- `validateJob` advances queued jobs through validation. Blocking findings fail the job.
- `review_required` jobs reach ready but cannot submit until `approveReview` records explicit approval.
- `submitJob` requires a configured transport adapter and a provider-returned job ID. It never fabricates submission success.
- Provider status updates are recorded only through `recordProviderStatus`.
- Retry is permitted only for a failed job with `error.retryable === true`, within the configured retry budget.
- Terminal states do not transition further.

## Job identity and provenance
The idempotency key maps to one deterministic job ID and an SHA-256 input fingerprint. Reusing a key with different input is rejected. The job snapshots the compiled payload and exact asset ID/version pins. Secrets and credentials must remain inside the transport implementation and are never stored in the job.

## Transport boundary
A transport adapter may implement:
- `submit({ job_id, idempotency_key, target, model_profile, model_version, payload, asset_version_pins }) → { providerJobId }`
- `cancel({ providerJobId })`

Provider polling/webhooks should call `recordProviderStatus` after authenticating and normalizing the provider event. This package does not assume provider endpoints, request fields, polling cadence, billing behavior, or output URLs.

## Workflow independence
Image, video, and native animation are separate targets. Video jobs do not require a keyframe job; keyframes remain an optional planning/asset workflow. A future application adapter may link jobs explicitly without coupling their lifecycles.

## Current limitations
The orchestrator supports an injected synchronous job store. The included JSON file adapter persists local desktop/MVP state but is single-process only. Durable cloud database storage, distributed locks, queue workers, webhook authentication, provider-specific transports, media storage, and UI integration remain separate production tasks.
