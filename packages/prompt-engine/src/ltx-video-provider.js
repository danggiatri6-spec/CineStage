import { createHash } from "node:crypto";
import { PromptEngineError } from "./errors.js";
import { InMemoryLtxJobStore } from "./ltx-job-store.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };
const retryableStatus = status => status === 408 || status === 409 || status === 425 || status === 429 || status >= 500;

function buildLtxPrompt(payload) {
  const sections = [
    ["Scene assets", payload.initial_state?.assets],
    ["Initial framing", payload.initial_state?.framing],
    ["Performance and action", payload.performance],
    ["Camera direction", payload.camera],
    ["Timing and beats", payload.timing],
    ["Audio direction", payload.audio_sync]
  ].filter(([, value]) => value != null);
  const prompt = sections.map(([name, value]) => name + ": " + (typeof value === "string" ? value : JSON.stringify(value))).join("\n\n");
  if (!prompt.trim()) fail("LTX_PROMPT_EMPTY", "Compiled video payload does not contain promptable shot direction.");
  if (prompt.length > 5000) fail("LTX_PROMPT_TOO_LONG", "LTX prompt exceeds the documented 5000 character limit.", { length: prompt.length });
  return prompt;
}

function findApprovedImageReference(payload) {
  const refs = payload.references ?? [];
  return refs.find(ref => ref.kind === "image" && ref.status === "approved" && typeof ref.uri === "string" && ref.uri.trim()) ?? null;
}

function throwIfAborted(signal) {
  if (signal?.aborted) {
    const error = new PromptEngineError("LTX_ABORTED", "LTX provider execution was aborted by the worker runtime.");
    error.retryable = false;
    throw error;
  }
}

function delay(ms, signal) {
  throwIfAborted(signal);
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      try { throwIfAborted(signal); } catch (error) { reject(error); }
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function providerError(code, message, retryable, details = {}) {
  const error = new PromptEngineError(code, message, details);
  error.retryable = retryable;
  return error;
}

/**
 * LTX API v2 adapter. Performs submit -> poll -> persist result.
 * outputStore must implement putFromUrl({ url, filename, contentType, metadata })
 * and return a durable { uri } descriptor. Credentials are injected, never stored here.
 */
export class LtxVideoProvider {
  #apiKey;
  #fetch;
  #outputStore;
  #jobStore;
  #mediaResolver;
  #mediaUploader;
  #model;
  #resolution;
  #fps;
  #duration;
  #generateAudio;
  #pollIntervalMs;
  #timeoutMs;
  #pollRetryAttempts;
  #pollRetryBaseMs;
  #baseUrl;

  constructor({
    apiKey, fetchImpl = globalThis.fetch, outputStore, jobStore = new InMemoryLtxJobStore(),
    mediaResolver, mediaUploader,
    model = "ltx-2-5-fast", resolution = "1280x720", fps = 24,
    durationSeconds = 8, generateAudio = true,
    pollIntervalMs = 5_000, timeoutMs = 15 * 60_000,
    pollRetryAttempts = 3, pollRetryBaseMs = 1_000,
    baseUrl = "https://api.ltx.io"
  } = {}) {
    if (typeof apiKey !== "string" || !apiKey.trim()) fail("LTX_API_KEY_REQUIRED", "LTX API key must be injected at runtime.");
    if (typeof fetchImpl !== "function") fail("LTX_FETCH_REQUIRED", "A fetch implementation is required.");
    if (!outputStore || typeof outputStore.putFromUrl !== "function") fail("LTX_OUTPUT_STORE_REQUIRED", "A durable outputStore.putFromUrl() adapter is required.");
    if (!jobStore || typeof jobStore.get !== "function" || typeof jobStore.put !== "function") fail("LTX_JOB_STORE_REQUIRED", "jobStore must implement async get() and put().");
    if (!["ltx-2-5-fast", "ltx-2-5-pro"].includes(model)) fail("LTX_MODEL_UNSUPPORTED", "This adapter currently supports documented LTX-2.5 Fast and Pro models only.", { model });
    const resolutions = ["1280x720", "720x1280", "720x720", "1080x720", "720x1080", "1920x1080", "1080x1920", "1080x1080", "1620x1080", "1080x1620", "2560x1440", "1440x2560", "1440x1440", "2160x1440", "1440x2160", "3840x2160", "2160x3840", "2160x2160", "3240x2160", "2160x3240"];
    if (!resolutions.includes(resolution)) fail("LTX_RESOLUTION_UNSUPPORTED", "Resolution is not in the documented LTX-2.5 support matrix.", { resolution });
    const isHighResolution = ["2560x1440", "1440x2560", "1440x1440", "2160x1440", "1440x2160", "3840x2160", "2160x3840", "2160x2160", "3240x2160"].includes(resolution);
    if (![24, 25, 48, 50].includes(fps)) fail("LTX_FPS_UNSUPPORTED", "LTX-2.5 supports 24, 25, 48, or 50 FPS.", { fps });
    const supportedDurations = model === "ltx-2-5-pro" || isHighResolution || fps === 48 || fps === 50 ? [6, 8, 10] : [6, 8, 10, 12, 14, 16, 18, 20];
    if (!supportedDurations.includes(durationSeconds)) fail("LTX_DURATION_UNSUPPORTED", "Duration is not supported for the selected LTX-2.5 model/resolution/FPS combination.", { model, resolution, fps, duration_seconds: durationSeconds });
    if (!Number.isFinite(pollIntervalMs) || pollIntervalMs < 1 || !Number.isFinite(timeoutMs) || timeoutMs < 1 ||
        !Number.isInteger(pollRetryAttempts) || pollRetryAttempts < 0 || !Number.isFinite(pollRetryBaseMs) || pollRetryBaseMs < 1) {
      fail("LTX_TIMING_INVALID", "Polling interval, timeout, and retry settings must be positive (retry attempts may be zero).");
    }
    this.#apiKey = apiKey;
    this.#fetch = fetchImpl;
    if (mediaResolver != null && typeof mediaResolver !== "function") fail("LTX_MEDIA_RESOLVER_INVALID", "mediaResolver must be a function.");
    if (mediaResolver && (!mediaUploader || typeof mediaUploader.upload !== "function")) fail("LTX_MEDIA_UPLOADER_REQUIRED", "mediaUploader.upload() is required when mediaResolver is configured.");
    this.#outputStore = outputStore;
    this.#jobStore = jobStore;
    this.#mediaResolver = mediaResolver;
    this.#mediaUploader = mediaUploader;
    this.#model = model;
    this.#resolution = resolution;
    this.#fps = fps;
    this.#duration = durationSeconds;
    this.#generateAudio = Boolean(generateAudio);
    this.#pollIntervalMs = pollIntervalMs;
    this.#timeoutMs = timeoutMs;
    this.#pollRetryAttempts = pollRetryAttempts;
    this.#pollRetryBaseMs = pollRetryBaseMs;
    this.#baseUrl = baseUrl.replace(/\/$/, "");
  }

  /**
   * Stage 1: submit once and durably bind the local task to the upstream job.
   * This method returns immediately after the provider accepts the generation.
   */
  async submit({ task, idempotencyKey, signal } = {}) {
    const payload = task?.payload?.payload;
    if (task?.target !== "video" || payload?.target !== "video") {
      fail("LTX_VIDEO_TASK_REQUIRED", "LTX provider accepts only compiled video generation tasks.");
    }
    if (typeof task.task_id !== "string" || !task.task_id.trim()) fail("LTX_TASK_ID_REQUIRED", "LTX staged submission requires a stable task_id.");
    throwIfAborted(signal);
    const prompt = buildLtxPrompt(payload);
    const imageReference = findApprovedImageReference(payload);
    let imageUri = imageReference?.uri ?? null;
    if (imageUri && !imageUri.startsWith("https://") && !imageUri.startsWith("data:") && !imageUri.startsWith("ltx://")) {
      if (!this.#mediaResolver) fail("LTX_IMAGE_REFERENCE_NOT_ACCESSIBLE", "Image reference is not an HTTPS, data, or LTX storage URI; configure mediaResolver and mediaUploader.", { reference_id: imageReference.reference_id, uri: imageUri });
      const media = await this.#mediaResolver(structuredClone(imageReference), { signal });
      throwIfAborted(signal);
      if (!media || media.body == null || !media.filename || !media.contentType) fail("LTX_MEDIA_RESOLUTION_FAILED", "mediaResolver must return { body, filename, contentType }.");
      const uploaded = await this.#mediaUploader.upload(media, { signal });
      throwIfAborted(signal);
      imageUri = uploaded.uri;
    }
    const endpoint = imageUri ? "image-to-video" : "text-to-video";
    const request = {
      prompt, model: this.#model, duration: this.#duration,
      resolution: this.#resolution, fps: this.#fps,
      generate_audio: this.#generateAudio
    };
    if (imageUri) request.image_uri = imageUri;
    const suppliedKey = idempotencyKey ?? task.payload?.idempotency_key;
    if (suppliedKey != null && (typeof suppliedKey !== "string" || suppliedKey.length < 1 || suppliedKey.length > 255)) {
      fail("LTX_IDEMPOTENCY_KEY_INVALID", "LTX Idempotency-Key must contain 1 to 255 characters.");
    }
    const fallbackIdentity = String(task.task_id ?? "ltx");
    const key = suppliedKey ?? ("cs-" + createHash("sha256").update(fallbackIdentity).digest("hex"));
    throwIfAborted(signal);
    const requestFingerprint = createHash("sha256").update(JSON.stringify({ endpoint, request })).digest("hex");
    const taskFingerprint = createHash("sha256").update(JSON.stringify(payload)).digest("hex");
    const taskKey = "ltx:" + createHash("sha256").update(String(task.task_id ?? key)).digest("hex");
    const existing = await this.#jobStore.get(taskKey);
    if (existing) {
      if (existing.request_fingerprint !== requestFingerprint || existing.task_fingerprint !== taskFingerprint || existing.endpoint !== endpoint ||
          (existing.idempotency_key != null && existing.idempotency_key !== key)) {
        fail("LTX_JOB_REQUEST_CONFLICT", "Persisted LTX job belongs to different immutable generation input or idempotency identity.", { task_id: task.task_id });
      }
      return { provider_job_id: existing.provider_job_id, task_key: taskKey, status: "submitted", resumed: true };
    }
    const submitted = await this.#request("/v2/" + endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify(request), signal
    });
    if (typeof submitted.id !== "string" || !submitted.id) {
      fail("LTX_INVALID_SUBMIT_RESPONSE", "LTX submit response did not contain a job id.");
    }
    const record = await this.#jobStore.put({
      key: taskKey, task_id: task.task_id, provider_job_id: submitted.id,
      idempotency_key: key, endpoint, request_fingerprint: requestFingerprint,
      task_fingerprint: taskFingerprint, submitted_at: new Date().toISOString()
    });
    return { provider_job_id: record.provider_job_id, task_key: taskKey, status: "submitted", resumed: false };
  }

  /** Stage 2: perform one status query; callers can release the worker between polls. */
  async poll({ task, providerJobId, signal } = {}) {
    if (!task || task.target !== "video") fail("LTX_VIDEO_TASK_REQUIRED", "LTX poll requires a video generation task.");
    if (typeof task.task_id !== "string" || !task.task_id.trim()) fail("LTX_TASK_ID_REQUIRED", "LTX polling requires the original stable task_id.");
    if (typeof providerJobId !== "string" || !providerJobId) fail("LTX_PROVIDER_JOB_ID_REQUIRED", "A provider job ID is required.");
    throwIfAborted(signal);
    const payload = task.payload?.payload;
    if (payload?.target !== "video") fail("LTX_VIDEO_TASK_REQUIRED", "LTX poll requires a compiled video payload.");
    const identity = String(task.task_id ?? providerJobId);
    const taskKey = "ltx:" + createHash("sha256").update(identity).digest("hex");
    const persisted = await this.#jobStore.get(taskKey);
    const taskFingerprint = createHash("sha256").update(JSON.stringify(payload)).digest("hex");
    if (!persisted || persisted.provider_job_id !== providerJobId || persisted.task_fingerprint !== taskFingerprint) {
      fail("LTX_PROVIDER_JOB_NOT_BOUND", "Provider job ID is not bound to this immutable CineStage task.", { task_id: task.task_id, provider_job_id: providerJobId });
    }
    const imageReference = findApprovedImageReference(payload);
    const endpoint = persisted.endpoint;
    if (endpoint !== (imageReference ? "image-to-video" : "text-to-video")) {
      fail("LTX_JOB_ENDPOINT_CONFLICT", "Persisted provider endpoint does not match the task's image-reference mode.", { task_id: task.task_id });
    }
    const status = await this.#request("/v2/" + endpoint + "/" + encodeURIComponent(providerJobId), { method: "GET", signal });
    if (status.status === "completed") {
      const videoUrl = status.result?.video_url;
      if (typeof videoUrl !== "string" || !videoUrl.startsWith("https://")) {
        fail("LTX_VIDEO_URL_MISSING", "Completed LTX job did not return a secure video_url.");
      }
      return { status: "completed", provider_job_id: providerJobId, result: status.result };
    }
    if (status.status === "failed") {
      const detail = status.error ?? {};
      throw providerError(detail.type ?? "LTX_JOB_FAILED", detail.message ?? "LTX generation job failed.", false, { provider_job_id: providerJobId });
    }
    if (["pending", "processing"].includes(status.status)) {
      return { status: status.status, provider_job_id: providerJobId };
    }
    fail("LTX_UNKNOWN_JOB_STATUS", "LTX returned an unknown job status.", { status: status.status, provider_job_id: providerJobId });
  }

  /** Stage 3: persist the provider's temporary result URL as a durable CineStage asset. */
  async persistResult({ task, providerJobId, result, signal } = {}) {
    if (!task || task.target !== "video" || task.payload?.payload?.target !== "video") {
      fail("LTX_VIDEO_TASK_REQUIRED", "LTX result persistence requires a video generation task.");
    }
    if (typeof task.task_id !== "string" || !task.task_id.trim()) fail("LTX_TASK_ID_REQUIRED", "LTX result persistence requires the original stable task_id.");
    throwIfAborted(signal);
    const videoUrl = result?.video_url;
    if (typeof videoUrl !== "string" || !videoUrl.startsWith("https://")) {
      fail("LTX_VIDEO_URL_MISSING", "Completed LTX job did not return a secure video_url.");
    }
    const payload = task.payload.payload;
    const taskKey = "ltx:" + createHash("sha256").update(String(task.task_id)).digest("hex");
    const persisted = await this.#jobStore.get(taskKey);
    const taskFingerprint = createHash("sha256").update(JSON.stringify(payload)).digest("hex");
    const imageReference = findApprovedImageReference(payload);
    const expectedEndpoint = imageReference ? "image-to-video" : "text-to-video";
    if (!persisted || persisted.provider_job_id !== providerJobId ||
        persisted.task_fingerprint !== taskFingerprint || persisted.endpoint !== expectedEndpoint) {
      fail("LTX_PROVIDER_JOB_NOT_BOUND", "Result persistence requires the provider job bound to this immutable CineStage task.", {
        task_id: task.task_id, provider_job_id: providerJobId
      });
    }
    const stored = await this.#outputStore.putFromUrl({
      url: videoUrl,
      filename: task.task_id + ".mp4",
      contentType: "video/mp4",
      metadata: { provider: "ltx", provider_job_id: providerJobId, model: this.#model, shot_id: payload.shot_id },
      signal
    });
    throwIfAborted(signal);
    if (!stored || typeof stored.uri !== "string" || !stored.uri) {
      fail("LTX_OUTPUT_PERSIST_FAILED", "Output store must return a durable uri.");
    }
    return {
      media_uri: stored.uri, content_type: "video/mp4", provider: "ltx",
      provider_job_id: providerJobId, model: this.#model,
      duration_seconds: result?.duration ?? this.#duration,
      resolution: this.#resolution, fps: this.#fps
    };
  }

  /**
   * Compatibility adapter for GenerationWorkerRuntime. New staged runtimes should
   * call submit(), poll(), and persistResult() as separate durable queue actions.
   */
  async generate({ task, idempotencyKey, signal } = {}) {
    const submitted = await this.submit({ task, idempotencyKey, signal });
    const deadline = Date.now() + this.#timeoutMs;
    while (Date.now() < deadline) {
      await delay(this.#pollIntervalMs, signal);
      let pollAttempt = 0;
      while (true) {
        try {
          const result = await this.poll({ task, providerJobId: submitted.provider_job_id, signal });
          if (result.status === "completed") return this.persistResult({ task, providerJobId: submitted.provider_job_id, result: result.result, signal });
          break;
        } catch (error) {
          if (error?.retryable !== true || pollAttempt >= this.#pollRetryAttempts || Date.now() >= deadline) throw error;
          const retryDelayMs = Math.min(this.#pollRetryBaseMs * (2 ** pollAttempt), Math.max(1, deadline - Date.now()));
          pollAttempt += 1;
          await delay(retryDelayMs, signal);
        }
      }
    }
    throw providerError("LTX_POLL_TIMEOUT", "LTX generation exceeded the configured polling timeout.", true, { provider_job_id: submitted.provider_job_id });
  }

  async #request(path, init) {
    let response;
    try {
      response = await this.#fetch(this.#baseUrl + path, {
        ...init,
        headers: { Authorization: "Bearer " + this.#apiKey, ...init.headers }
      });
    } catch (cause) {
      if (init.signal?.aborted) throwIfAborted(init.signal);
      throw providerError("LTX_NETWORK_ERROR", cause?.message ?? "LTX network request failed.", true);
    }
    let body;
    try { body = await response.json(); } catch { body = {}; }
    if (!response.ok) {
      const detail = body.error ?? body;
      throw providerError(
        detail.type ?? "LTX_HTTP_" + response.status,
        detail.message ?? "LTX API request failed with HTTP " + response.status,
        retryableStatus(response.status),
        { http_status: response.status }
      );
    }
    return body;
  }
}
