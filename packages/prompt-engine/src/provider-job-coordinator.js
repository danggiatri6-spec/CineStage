import { randomUUID } from "node:crypto";
import { PromptEngineError } from "./errors.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };
const clone = value => structuredClone(value);
const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

/**
 * Reference coordinator for the provider-side async lifecycle.
 * A production store must implement these operations transactionally.
 */
export class InMemoryProviderJobStore {
  #jobs = new Map();
  get(id) { const value = this.#jobs.get(id); return value ? clone(value) : null; }
  list() { return [...this.#jobs.values()].map(clone); }
  insert(job) {
    const current = this.#jobs.get(job.job_id);
    if (current) {
      if (current.task_id !== job.task_id || current.provider_job_id !== job.provider_job_id || JSON.stringify(current.task) !== JSON.stringify(job.task)) fail("PROVIDER_JOB_CONFLICT", "Provider job ID is already bound to another task.", { job_id: job.job_id });
      return clone(current);
    }
    this.#jobs.set(job.job_id, clone(job));
    return clone(job);
  }
  update(id, mutate) {
    const current = this.#jobs.get(id);
    if (!current) fail("PROVIDER_JOB_NOT_FOUND", "Provider job does not exist.", { job_id: id });
    const next = mutate(clone(current));
    this.#jobs.set(id, clone(next));
    return clone(next);
  }
}

/**
 * Separates provider submission from scheduled polling and result persistence.
 * The coordinator never calls a model API; workers execute the claimed phase.
 */
export class ProviderJobCoordinator {
  #store;
  #clock;
  #leaseMs;
  constructor({ store = new InMemoryProviderJobStore(), clock = () => Date.now(), leaseMs = 30_000 } = {}) {
    if (!store || typeof store.insert !== "function" || typeof store.get !== "function" || typeof store.list !== "function" || typeof store.update !== "function") {
      fail("PROVIDER_JOB_STORE_INVALID", "Provider job store must implement insert/get/list/update.");
    }
    if (!Number.isFinite(leaseMs) || leaseMs < 1) fail("PROVIDER_JOB_LEASE_INVALID", "leaseMs must be positive.");
    this.#store = store; this.#clock = clock; this.#leaseMs = leaseMs;
  }

  recordSubmitted({ jobId, taskId, provider, providerJobId, task, submittedAt = this.#clock() } = {}) {
    for (const [name, value] of Object.entries({ jobId, taskId, provider, providerJobId })) {
      if (typeof value !== "string" || !value.trim()) fail("PROVIDER_JOB_INPUT_INVALID", name + " is required.");
    }
    const existing = this.#store.get(jobId);
    if (existing) {
      if (existing.task_id !== taskId || existing.provider_job_id !== providerJobId || existing.provider !== provider || JSON.stringify(existing.task) !== JSON.stringify(task)) {
        fail("PROVIDER_JOB_CONFLICT", "A local job ID cannot be rebound to another provider task.", { job_id: jobId });
      }
      return existing;
    }
    return this.#store.insert({
      job_id: jobId, task_id: taskId, provider, provider_job_id: providerJobId,
      task: clone(task), state: "poll_queued", phase: "poll",
      next_run_at: submittedAt, attempt_count: 0, lease: null,
      result: null, error: null, created_at: submittedAt, updated_at: submittedAt
    });
  }

  claimDue({ workerId, phases = ["poll", "persist"] } = {}) {
    if (typeof workerId !== "string" || !workerId.trim()) fail("PROVIDER_WORKER_ID_REQUIRED", "workerId is required.");
    const allowed = new Set(phases);
    const now = this.#clock();
    const candidate = this.#store.list()
      .filter(job => (job.state === "poll_queued" && allowed.has("poll") || job.state === "persist_queued" && allowed.has("persist")) && job.next_run_at <= now)
      .sort((a, b) => a.next_run_at - b.next_run_at || a.created_at - b.created_at)[0];
    if (!candidate) return null;
    const claimed = this.#store.update(candidate.job_id, job => {
      if (!["poll_queued", "persist_queued"].includes(job.state) || job.next_run_at > now) return job;
      const phase = job.state === "poll_queued" ? "poll" : "persist";
      return { ...job, state: phase === "poll" ? "poll_leased" : "persist_leased", phase,
        attempt_count: job.attempt_count + 1,
        lease: { worker_id: workerId, token: randomUUID(), expires_at: now + this.#leaseMs },
        updated_at: now };
    });
    return claimed.lease?.worker_id === workerId && claimed.lease?.expires_at > now ? claimed : null;
  }

  scheduleNextPoll({ jobId, workerId, leaseToken, delayMs, status } = {}) {
    if (!Number.isFinite(delayMs) || delayMs < 0) fail("PROVIDER_POLL_DELAY_INVALID", "delayMs must be non-negative.");
    return this.#withLease(jobId, workerId, leaseToken, ["poll_leased"], job => ({
      ...job, state: "poll_queued", phase: "poll", next_run_at: this.#clock() + delayMs,
      last_provider_status: status ?? "pending", lease: null, updated_at: this.#clock()
    }));
  }

  enqueuePersistence({ jobId, workerId, leaseToken, result } = {}) {
    if (!result || typeof result !== "object") fail("PROVIDER_RESULT_INVALID", "Completed provider result must be an object.");
    return this.#withLease(jobId, workerId, leaseToken, ["poll_leased"], job => ({
      ...job, state: "persist_queued", phase: "persist", next_run_at: this.#clock(),
      result: clone(result), lease: null, updated_at: this.#clock()
    }));
  }

  completePersistence({ jobId, workerId, leaseToken, output } = {}) {
    if (!output || typeof output !== "object" || typeof output.media_uri !== "string" || !output.media_uri) {
      fail("PROVIDER_OUTPUT_INVALID", "Persisted output must contain a durable media_uri.");
    }
    return this.#withLease(jobId, workerId, leaseToken, ["persist_leased"], job => ({
      ...job, state: "succeeded", output: clone(output), lease: null, updated_at: this.#clock()
    }));
  }

  failPhase({ jobId, workerId, leaseToken, error, retryable = false, retryDelayMs = 0 } = {}) {
    if (retryable && (!Number.isFinite(retryDelayMs) || retryDelayMs < 0)) fail("PROVIDER_RETRY_DELAY_INVALID", "retryDelayMs must be non-negative.");\n    return this.#withLease(jobId, workerId, leaseToken, ["poll_leased", "persist_leased"], job => ({
      ...job,
      state: retryable ? (job.phase === "poll" ? "poll_queued" : "persist_queued") : "failed",
      next_run_at: this.#clock() + retryDelayMs,
      error: { code: error?.code ?? "PROVIDER_JOB_FAILED", message: error?.message ?? "Provider job phase failed.", retryable: Boolean(retryable) },
      lease: null, updated_at: this.#clock()
    }));
  }

  reapExpired() {
    const now = this.#clock(), requeued = [], failed = [];
    for (const job of this.#store.list()) {
      if (!job.lease || job.lease.expires_at > now || TERMINAL.has(job.state)) continue;
      this.#store.update(job.job_id, current => {
        if (!current.lease || current.lease.token !== job.lease.token || current.lease.expires_at > now) return current;
        if (current.attempt_count >= 5) {
          failed.push(current.job_id);
          return { ...current, state: "failed", error: { code: "PROVIDER_PHASE_LEASE_EXHAUSTED", retryable: false }, lease: null, updated_at: now };
        }
        requeued.push(current.job_id);
        return { ...current, state: current.phase === "poll" ? "poll_queued" : "persist_queued", next_run_at: now, lease: null, updated_at: now };
      });
    }
    return { requeued, failed };
  }

  get(jobId) { return this.#store.get(jobId); }
  list() { return this.#store.list(); }

  #withLease(jobId, workerId, leaseToken, states, mutate) {
    const now = this.#clock();
    return this.#store.update(jobId, job => {
      if (!states.includes(job.state) || !job.lease || job.lease.worker_id !== workerId ||
          job.lease.token !== leaseToken || job.lease.expires_at <= now) {
        fail("PROVIDER_PHASE_LEASE_NOT_HELD", "Worker does not hold the active provider phase lease.", { job_id: jobId, worker_id: workerId });
      }
      return mutate(job);
    });
  }
}
