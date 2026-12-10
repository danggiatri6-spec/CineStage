# LTX-2.5 Direct API Provider

## Status and boundary

`LtxVideoProvider` implements the existing Python `GenerationProvider` protocol. It does not create a second queue, worker, retry scheduler, or job database. `ExecutionService` remains the sole owner of durable task state, provider job ID persistence, poll scheduling, leases, retry decisions, authorization, and immutable input snapshots.

The adapter uses the LTX V2 asynchronous API. The endpoint paths, bearer authentication, request fields, response lifecycle, and supported model identifiers were checked against the official API reference on 2026-12-10:
- Text-to-video: https://docs.ltx.io/api-documentation/api-reference/async-video-generation/submit-text-to-video/
- Image-to-video: https://docs.ltx.io/api-documentation/api-reference/async-video-generation/submit-image-to-video/
- LTX-2.5 support matrix: https://docs.ltx.io/models/ltx-2-5
- V1-to-V2 migration and polling: https://docs.ltx.io/migrate-v1-to-v2/

## Configuration

Construct the adapter during trusted server bootstrap; inject the API key through the deployment secret manager, never through a client request:

```python
client = UrllibLtxClient(api_key=settings.ltx_api_key)
provider = LtxVideoProvider(
    model_id="ltx-2-5-fast",
    client=client,
    output_persister=durable_media_output_persister,
    resolution="1280x720",
    fps=24,
    duration_seconds=8,
    generate_audio=True,
)
configure_ltx_provider(app, provider, ltx_capabilities)
```

The `output_persister` must securely fetch the temporary HTTPS `video_url`, validate content, persist the bytes to the configured media store, register the generated asset, and return a durable `{"asset_uri":"..." }` descriptor. A temporary provider URL is never returned as a completed CineStage asset.

## Prompt and reference contract

The adapter accepts a compiled package with a non-empty `positive_prompt` and optional approved references in `asset_bindings[*].reference_images` or `task_parameters.reference_images`. Reference IDs are resolved by the existing ExecutionService into `resolved_media`; the adapter selects the first reference and passes its signed HTTPS URI as `image_uri`. No arbitrary client-supplied URI is accepted as an asset reference.

The initial adapter deliberately supports one first-frame image reference only. It does not claim multi-reference, last-frame, audio-to-video, retake, extend, or cancellation support. The prompt must not exceed the documented 5,000-character limit.

## Durable provider-job identity

LTX has separate polling paths for text-to-video and image-to-video. The adapter stores the endpoint discriminator in the provider job ID returned to ExecutionService (`text-to-video:<upstream-id>` or `image-to-video:<upstream-id>`). ExecutionService persists that opaque string in its existing job/attempt records; polling therefore survives process restarts without an in-memory LTX job store.

The vendor Idempotency-Key is passed through from CineStage's immutable job idempotency key. LTX documents this as a deduplication mechanism. CineStage still persists the returned provider job ID before the next poll.

## Model constraints

The constructor validates the LTX-2.5 Fast/Pro model identifiers, supported output resolutions, FPS, and duration combinations from the published support matrix. Fast supports longer durations at 720p/1080p for 24/25 FPS; high-resolution and 48/50 FPS jobs are limited to 6/8/10 seconds. Pro is limited to 6/8/10 seconds.

## Known limitations

- The current adapter supports only the `video` route.
- One image reference is supported; multiple references are not silently collapsed into a multi-image API request.
- Cancellation fails closed until LTX documents and we implement a verified job-scoped cancellation endpoint.
- The adapter persists output synchronously inside the poll call after completion. If media persistence fails, ExecutionService schedules another poll; the persister must therefore be idempotent by provider/job ID to avoid duplicate assets.
- The output persister is a deployment integration point and must be wired to the real Asset/Media store before production use.
- Mock tests do not prove account-level API access, billing, or real model generation.

## Verification checklist

1. Register `provider_id="ltx"` and exact `model_id` capabilities in the authoritative `ProviderRegistry`.
2. Configure the LTX API key only in the backend worker environment.
3. Wire an idempotent output persister to the media store and asset repository.
4. Run `pytest backend/tests/test_ltx_provider.py backend/tests/test_execution_*.py`.
5. Run a controlled low-resolution real API smoke test with explicit user authorization and a bounded spend limit.
6. Verify the final media asset is durable, retrievable, and associated with the originating shot/job.


## Registry integration

The Director API exposes `configure_ltx_provider(app, provider, capabilities)`. It validates the provider/model identity and video-mode declaration, then registers the adapter in the same `ProviderRegistry` used by compilation and ExecutionService. Do not create a separate LTX registry or pass a plain dictionary in production.

The LTX adapter normalizes repeated copies of the same reference ID across `asset_bindings` and `task_parameters` before enforcing its one-distinct-reference limit. This matches the compiler's pinned asset contract without mistaking duplicate representations of one image for multiple images.


## Durable generated-video persistence

`cinestage.execution.ltx_output` now provides:

- `LocalGeneratedVideoStore`: content-addressed MP4 storage under a configured root, with SHA-256 verification on reads and an atomic provider/job index. Repeated completion polls for the same provider job return the existing asset record; a different payload for the same job identity fails closed.
- `LtxOutputPersister`: bounded HTTPS download, exact hostname allow-list, redirect refusal, response content-type and MP4 `ftyp` signature checks, and a configurable maximum byte count. It returns a stable `asset://video/<sha256>` URI rather than the expiring vendor URL.
- The components are exported from `cinestage.execution` and can be injected as the existing `output_persister` callback:

```python
from cinestage.execution import (
    LocalGeneratedVideoStore, LtxOutputPersister, LtxVideoProvider,
)

video_store = LocalGeneratedVideoStore("/var/lib/cinestage/generated", max_bytes=512 * 1024 * 1024)
persist_output = LtxOutputPersister(
    store=video_store,
    allowed_hosts={"<exact-host-from-LTX-result-delivery-contract>"},
)
provider = LtxVideoProvider(
    model_id="ltx-2-5-fast",
    client=ltx_client,
    output_persister=persist_output,
)
```

Do not guess or wildcard the CDN host. Configure the exact host(s) observed in the LTX account's result delivery contract. The local store is suitable for desktop/single-node deployments; cloud deployments should provide an object-store implementation with the same durable, idempotent contract. The `asset://video/<sha256>` scheme is a stable storage identifier; a production API media-serving route and authorization layer must resolve it before clients can stream or download the bytes. This implementation does not yet mutate Asset Bible reference metadata or the native CelStudio asset index: generated outputs remain execution artifacts until a user explicitly promotes a selected take into the project library.


## Authenticated generated-video retrieval

The Director app can install any `read_video(content_sha256) -> bytes` implementation with `configure_generated_video_store(app, store)`. The local deployment uses `LocalGeneratedVideoStore`; cloud deployments can inject an object-store reader implementing the same protocol. A completed execution job exposes its durable video at:

```http
GET /api/v1/execution/jobs/{job_id}/video
```

The route first loads the job through `ExecutionService.get_job(..., principal=...)`, so the existing tenant/project execution authorization is applied before resolving the content-addressed URI. It only serves succeeded jobs with a strictly validated `asset://video/<64-char-sha256>` identifier, verifies the stored bytes through the store's SHA-256 check, and responds as private, non-cacheable MP4 with `nosniff`. It does not expose a public digest-only URL. The route currently returns a complete MP4 response rather than HTTP byte-range streaming; range support is a later playback optimization.
