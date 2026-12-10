import { createHash } from "node:crypto";
import { PromptEngineError } from "./errors.js";

const TARGETS = new Set(["image", "video", "native_animation"]);
const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);
const ALLOWED = {
  queued: new Set(["validating", "cancelled"]),
  validating: new Set(["ready", "failed", "cancelled"]),
  ready: new Set(["submitted", "cancelled"]),
  submitted: new Set(["running", "succeeded", "failed", "cancelled"]),
  running: new Set(["succeeded", "failed", "cancelled"]),
  failed: new Set(["queued"]),
  succeeded: new Set(),
  cancelled: new Set()
};

const clone = value => structuredClone(value);
const digest = value => createHash("sha256").update(JSON.stringify(value)).digest("hex");
const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };

/**
 * Provider-neutral generation job coordinator.
 * It owns job metadata and state transitions; a transport adapter owns provider I/O.
 */
export class GenerationOrchestrator {
  #jobs = new Map();
  #idempotency = new Map();
  #transport;
  #clock;
  #store;

  constructor({ transport = null, clock = () => new Date().toISOString(), store = null } = {}) {
    this.#transport = transport;
    this.#clock = clock;
    this.#store = store;
    if (store) {
      if (typeof store.load !== "function" || typeof store.save !== "function") {
        fail("INVALID_JOB_STORE", "Job store must implement load() and save(snapshot).");
      }
      const snapshot = store.load();
      for (const job of snapshot.jobs ?? []) {
        this.#jobs.set(job.job_id, clone(job));
        this.#idempotency.set(job.idempotency_key, job.job_id);
      }
    }
  }

  #persist() {
    if (this.#store) this.#store.save({ jobs: [...this.#jobs.values()].map(clone) });
  }

  createJob({ compiled, target, modelProfile, modelVersion = null, idempotencyKey, retryPolicy = {} }) {
    if (!compiled?.payload || !compiled?.provenance?.shot_id) fail("INVALID_JOB_INPUT", "A compiled payload and shot provenance are required.");
    if (!TARGETS.has(target)) fail("UNKNOWN_TARGET", "Unsupported generation target.", { target });
    if (!idempotencyKey || typeof idempotencyKey !== "string") fail("IDEMPOTENCY_KEY_REQUIRED", "A stable idempotencyKey is required.");
    const fingerprint = digest({ payload: compiled.payload, provenance: compiled.provenance, target, modelProfile, modelVersion });
    const existingId = this.#idempotency.get(idempotencyKey);
    if (existingId) {
      const existing = this.#jobs.get(existingId);
      if (existing.input_fingerprint !== fingerprint) fail("IDEMPOTENCY_CONFLICT", "The idempotency key was already used for different input.", { job_id: existingId });
      return clone(existing);
    }
    const jobId = `gen_${digest({ fingerprint, idempotencyKey }).slice(0, 16)}`;
    const now = this.#clock();
    const job = {
      job_id: jobId, idempotency_key: idempotencyKey, input_fingerprint: fingerprint,
      shot_id: compiled.provenance.shot_id, target, model_profile: modelProfile ?? "unspecified",
      model_version: modelVersion, payload: clone(compiled.payload),
      validation: clone(compiled.validation ?? { status: "passed", findings: [] }),
      asset_version_pins: clone(compiled.provenance.asset_versions ?? []),
      state: "queued", attempt_count: 0,
      retry_policy: { max_attempts: Math.max(0, retryPolicy.maxAttempts ?? 0) },
      provider_job_id: null, output: null, error: null,
      created_at: now, updated_at: now,
      events: [{ type: "job_created", state: "queued", at: now }]
    };
    this.#jobs.set(jobId, job);
    this.#idempotency.set(idempotencyKey, jobId);
    this.#persist();
    return clone(job);
  }

  getJob(jobId) {
    const job = this.#jobs.get(jobId);
    if (!job) fail("JOB_NOT_FOUND", "Generation job does not exist.", { job_id: jobId });
    return clone(job);
  }

  listJobs({ shotId = null, state = null } = {}) {
    return [...this.#jobs.values()]
      .filter(job => (!shotId || job.shot_id === shotId) && (!state || job.state === state))
      .map(clone);
  }

  #transition(job, next, metadata = {}) {
    if (!ALLOWED[job.state]?.has(next)) fail("INVALID_STATE_TRANSITION", `Cannot transition job from ${job.state} to ${next}.`, { job_id: job.job_id, from: job.state, to: next });
    const at = this.#clock();
    job.state = next;
    job.updated_at = at;
    job.events.push({ type: "state_changed", state: next, at, ...clone(metadata) });
    this.#persist();
  }

  validateJob(jobId) {
    const job = this.#require(jobId);
    this.#transition(job, "validating");
    const blocking = (job.validation.findings ?? []).filter(item => item.severity === "blocking");
    if (blocking.length) {
      job.error = { code: "VALIDATION_BLOCKED", retryable: false, findings: clone(blocking) };
      this.#transition(job, "failed", { error_code: "VALIDATION_BLOCKED" });
    } else {
      this.#transition(job, "ready", { review_required: job.validation.status === "review_required" });
    }
    return clone(job);
  }

  approveReview(jobId, { approved, reviewer = "human" } = {}) {
    const job = this.#require(jobId);
    if (job.state !== "ready" || job.validation.status !== "review_required") fail("REVIEW_NOT_PENDING", "This job has no pending review.");
    if (!approved) fail("REVIEW_NOT_APPROVED", "Review must be explicitly approved before submission.");
    job.events.push({ type: "review_approved", reviewer, at: this.#clock() });
    job.validation.review_approved = true;
    job.updated_at = this.#clock();
    this.#persist();
    return clone(job);
  }

  async submitJob(jobId) {
    const job = this.#require(jobId);
    if (job.state !== "ready") fail("JOB_NOT_READY", "Only ready jobs can be submitted.", { state: job.state });
    if (job.validation.status === "review_required" && !job.validation.review_approved) fail("REVIEW_REQUIRED", "Human review approval is required before submission.");
    if (!this.#transport || typeof this.#transport.submit !== "function") fail("TRANSPORT_NOT_CONFIGURED", "No generation transport adapter is configured.");
    const result = await this.#transport.submit({
      job_id: job.job_id, attempt_count: job.attempt_count + 1, idempotency_key: job.idempotency_key, target: job.target,
      model_profile: job.model_profile, model_version: job.model_version,
      payload: clone(job.payload), asset_version_pins: clone(job.asset_version_pins)
    });
    if (!result?.providerJobId) fail("INVALID_TRANSPORT_RESPONSE", "Transport submit must return providerJobId.");
    job.provider_job_id = result.providerJobId;
    job.attempt_count += 1;
    this.#transition(job, "submitted", { provider_job_id: result.providerJobId });
    return clone(job);
  }

  recordProviderStatus(jobId, { status, output = null, error = null } = {}) {
    const job = this.#require(jobId);
    if (status === "running" || status === "succeeded" || status === "failed" || status === "cancelled") {
      if (status === "failed") job.error = clone(error ?? { code: "PROVIDER_FAILED", retryable: false });
      if (status === "succeeded") job.output = clone(output);
      this.#transition(job, status, { provider_status: status });
      return clone(job);
    }
    fail("UNKNOWN_PROVIDER_STATUS", "Unsupported provider status.", { status });
  }

  retryJob(jobId) {
    const job = this.#require(jobId);
    if (job.state !== "failed") fail("JOB_NOT_RETRYABLE_STATE", "Only failed jobs can be retried.");
    if (!job.error?.retryable) fail("NON_RETRYABLE_FAILURE", "The recorded failure is not retryable.");
    if (job.attempt_count >= job.retry_policy.max_attempts + 1) fail("RETRY_LIMIT_REACHED", "The configured retry limit has been reached.");
    job.error = null;
    job.output = null;
    job.provider_job_id = null;
    this.#transition(job, "queued", { retry: true });
    return clone(job);
  }

  async cancelJob(jobId) {
    const job = this.#require(jobId);
    if (!ALLOWED[job.state]?.has("cancelled")) fail("JOB_NOT_CANCELLABLE", "This job cannot be cancelled in its current state.");
    if (["submitted", "running"].includes(job.state)) {
      if (!this.#transport || typeof this.#transport.cancel !== "function") fail("TRANSPORT_NOT_CONFIGURED", "Transport cancellation is not configured.");
      await this.#transport.cancel({ providerJobId: job.provider_job_id });
    }
    this.#transition(job, "cancelled");
    return clone(job);
  }

  #require(jobId) {
    const job = this.#jobs.get(jobId);
    if (!job) fail("JOB_NOT_FOUND", "Generation job does not exist.", { job_id: jobId });
    return job;
  }
}
