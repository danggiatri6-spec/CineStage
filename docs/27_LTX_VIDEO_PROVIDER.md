# LTX Video Provider (API v2)

## Scope

`LtxVideoProvider` is the first concrete hosted video adapter for the provider-neutral `GenerationWorkerRuntime`. It implements the adapter contract `generate({ task, idempotencyKey })` and supports text-to-video and image-to-video through LTX's asynchronous v2 API.

Official API references:
- Text-to-video: https://docs.ltx.io/api-documentation/api-reference/async-video-generation/submit-text-to-video
- Image-to-video: https://docs.ltx.io/api-documentation/api-reference/async-video-generation/submit-image-to-video
- Async job lifecycle, polling, signed URL retention: https://docs.ltx.io/async-jobs
- LTX-2.5 model/resolution/FPS/duration matrix: https://docs.ltx.io/models/ltx-2-5

## Configuration

Inject credentials and infrastructure dependencies at runtime; never store API keys in source, job payloads, or logs.

```js
const provider = new LtxVideoProvider({
  apiKey: process.env.LTX_API_KEY,
  model: "ltx-2-5-fast",
  resolution: "1280x720",
  fps: 24,
  durationSeconds: 8,
  generateAudio: true,
  outputStore: new FileSystemOutputStore({
    directory: process.env.CINESTAGE_OUTPUT_DIR
  })
});
```

The output store is deliberately injected. LTX result URLs are signed and expire; the adapter must persist the generated media before reporting success. A deployment should stream to storage rather than buffering large 4K files in memory.

For PC/local execution, `FileSystemOutputStore` is included. It streams the signed MP4 into a configured directory, enforces a maximum byte count, rejects non-HTTPS and non-allowlisted hosts, writes with restrictive permissions, and returns a `file://` URI. Its default host allowlist is `storage.googleapis.com`; override only when the official LTX response host requires it.

## Request selection and payload mapping

- A compiled video task with an approved image reference (`kind=image`, `status=approved`, HTTPS URI) uses `POST /v2/image-to-video`.
- Otherwise it uses `POST /v2/text-to-video`.
- Prompt sections are derived from the compiled shot payload: initial assets/framing, performance, camera, timing, and audio direction.
- The adapter sends a stable per-worker-attempt `Idempotency-Key`, model, duration, resolution, FPS, and audio flag.
- It polls the matching `GET /v2/{endpoint}/{job_id}` until completed or failed, then persists `result.video_url`.
- Transient polling network/5xx/429 errors are retried with bounded exponential backoff without resubmitting the paid generation job.

The current adapter uses explicit configured duration and output settings. It does not silently round unsupported shot durations or infer a missing reference image. LTX's model support matrix must be reflected in UI validation before users select arbitrary duration/resolution/FPS combinations.

## Failure semantics

- Network failures, HTTP 408/409/425/429 and 5xx are marked retryable.
- Authentication, validation and terminal provider job failures are non-retryable by default.
- Poll timeout is retryable, but the provider job ID is included in error details. Before retrying a timed-out attempt, an operator/recovery worker should reconcile provider-side state to avoid duplicate paid generation.
- Unknown job statuses and malformed responses fail closed.
- A successful provider result is not reported until the output store returns a durable URI.

## Limitations / next work

- This adapter currently supports video only; image and native-animation providers remain separate.
- `LtxMediaUploader` now implements the documented signed upload flow: request a signed URL from `POST /v1/upload`, PUT the bytes with every returned `required_headers` value, and pass the returned `storage_uri` to generation.
- For private/local scene references, inject `mediaResolver(reference)` to return `{ body, filename, contentType }` and inject `mediaUploader` (an `LtxMediaUploader` instance). Public HTTPS, data URIs, and existing `ltx://` URIs are passed through without uploading.
- The upload adapter enforces the 200 MB upload cap, 15 MB image input cap, and documented MIME types. LTX storage inputs remain available for 24 hours; the signed upload URL expires after one hour.
- Example:
  
  ```js
  const mediaUploader = new LtxMediaUploader({ apiKey: process.env.LTX_API_KEY });
  const provider = new LtxVideoProvider({
    apiKey: process.env.LTX_API_KEY,
    mediaUploader,
    mediaResolver: async reference => localAssetStore.read(reference.uri)
  });
  ```
- The provider now exposes separate `submit()`, `poll()`, and `persistResult()` methods so a workflow coordinator can schedule each phase independently. The existing `GenerationWorkerRuntime` compatibility path still calls `generate()`, which composes those methods and polls within one worker call; worker-lease release between stages is not yet wired into the queue runtime.
- The provider's resolver is an application boundary: it must authorize asset access and return bytes from the local/project asset store. Do not accept arbitrary filesystem paths from untrusted job payloads.
- Worker lease loss or local queue cancellation now passes an `AbortSignal` into the provider and stops local polling/delays. The LTX API's documented generation flow exposes submit/status/download; no remote cancel operation is documented here, so aborting locally does **not** cancel the upstream generation or guarantee billing stops. The worker result is fenced and cannot be committed after cancellation. Persisted provider job IDs now allow the same worker task to resume polling after a restart; the worker lease is still occupied while polling.
- `FileSystemOutputStore` is a desktop/single-machine option. Cloud deployments should inject an object-storage adapter and return a durable cloud URI.
- API credentials, output storage, provider job recovery, and account quota management are deployment responsibilities.


## Durable provider-job recovery

```js
import { LtxVideoProvider, JsonFileLtxJobStore } from "@cinestage/prompt-engine";

const provider = new LtxVideoProvider({
  apiKey: process.env.LTX_API_KEY,
  outputStore,
  jobStore: new JsonFileLtxJobStore({ filePath: "./data/ltx-provider-jobs.json" })
});
```

- `jobStore` implements asynchronous `get(key)` and `put(record)`.
- A task-scoped stable key maps to the immutable provider-request fingerprint, canonical shot-payload fingerprint, endpoint, and LTX provider job ID. Polling rejects a mismatched task ID, provider job ID, or changed shot payload.
- On worker restart/retry of the same worker task, the adapter reuses the persisted provider job ID and resumes polling; it does not submit a second generation request.
- If the same task key is presented with different generation input, the adapter fails closed with `LTX_JOB_REQUEST_CONFLICT`.
- The default in-memory store is for tests/development only. `JsonFileLtxJobStore` is a single-process desktop persistence option.
- Cloud workers must inject a shared transactional implementation with a unique key constraint and atomic insert-if-absent semantics. Do not share a JSON file between cloud workers.
- This protects recovery after the provider job ID has been persisted. If the process crashes after the remote submit response but before local persistence, the stable LTX idempotency key is the secondary protection; verify provider-side idempotency retention against the deployed API contract.
- The adapter still polls within a Worker execution. Splitting submission and polling into separate durable queue stages is a later optimization; current recovery prevents duplicate submission but does not yet release the worker lease during generation.


## Staged provider lifecycle (new)

The adapter exposes three independently callable operations:

1. `submit({ task, idempotencyKey, signal })` submits the generation request, persists the upstream job ID in `jobStore`, and returns `{ provider_job_id, task_key, status: "submitted" }`. If the same immutable task is resumed, it reuses the persisted upstream ID and does not submit again.
2. `poll({ task, providerJobId, signal })` performs exactly one status query. It returns `pending`, `processing`, or `completed`; terminal provider failures throw a typed error. It does not sleep, retry, or download media.
3. `persistResult({ task, providerJobId, result, signal })` transfers the completed temporary URL into the configured durable output store and returns the CineStage media descriptor.

A future durable workflow coordinator should enqueue a poll-due record after `submit()`, release the submit worker immediately, and schedule the next poll with backoff when the result remains pending. A result-persistence task should be enqueued only after completion. The current worker runtime has not yet been changed to perform this orchestration; its `generate()` compatibility method still holds a lease while polling.

The staged methods are useful now for integration tests and for a forthcoming provider-job scheduler, but they are not by themselves a durable scheduler. The existing `jobStore` persists provider identity only; it does not yet persist poll due-times, poll attempts, result-download state, or cross-worker leases. Cloud deployment still requires a transactional provider-job queue/store with atomic claim and recovery semantics.
