import { randomUUID } from "node:crypto";
import { PromptEngineError } from "./errors.js";

const TARGETS = new Set(["image", "video", "native_animation"]);
const clone = value => structuredClone(value);
const stable = value => {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])]));
  return value;
};
const sameTask = (a, b) => JSON.stringify(stable({
  task_id: a.task_id, target: a.target, payload: a.payload, max_attempts: a.max_attempts
})) === JSON.stringify(stable({
  task_id: b.task_id, target: b.target, payload: b.payload, max_attempts: b.max_attempts
}));
const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };

export class WorkerCoordinator {
  #store; #clock; #leaseMs; #workerTtlMs; #workers = new Map();
  constructor({ store, clock = () => Date.now(), leaseMs = 60_000, workerTtlMs = 30_000 } = {}) {
    for (const method of ["enqueue", "claimNext", "heartbeatLease", "finish", "reapExpired", "get", "cancelTask"]) {
      if (typeof store?.[method] !== "function") fail("INVALID_WORKER_STORE", "Worker store must implement " + method + "().");
    }
    if (!Number.isFinite(leaseMs) || leaseMs < 1 || !Number.isFinite(workerTtlMs) || workerTtlMs < 1) fail("INVALID_WORKER_TIMING", "Lease and worker TTL must be positive finite milliseconds.");
    this.#store = store; this.#clock = clock; this.#leaseMs = leaseMs; this.#workerTtlMs = workerTtlMs;
  }
  registerWorker({ workerId, capabilities = [], metadata = {} } = {}) {
    if (typeof workerId !== "string" || !workerId.trim()) fail("WORKER_ID_REQUIRED", "A non-empty workerId is required.");
    if (!Array.isArray(capabilities) || !capabilities.length || capabilities.some(x => !TARGETS.has(x))) fail("INVALID_WORKER_CAPABILITIES", "Declare one or more supported generation targets.");
    const now = this.#clock();
    const worker = { worker_id: workerId, capabilities: [...new Set(capabilities)], metadata: clone(metadata), registered_at: now, heartbeat_at: now };
    this.#workers.set(workerId, worker); return clone(worker);
  }
  heartbeatWorker(workerId) { const w = this.#requireLiveWorker(workerId); w.heartbeat_at = this.#clock(); return clone(w); }
  enqueue({ taskId, target, payload, maxAttempts = 3 } = {}) {
    if (typeof taskId !== "string" || !taskId.trim()) fail("TASK_ID_REQUIRED", "A non-empty taskId is required.");
    if (!TARGETS.has(target)) fail("UNKNOWN_TARGET", "Unsupported worker task target.", { target });
    if (!Number.isInteger(maxAttempts) || maxAttempts < 1) fail("INVALID_MAX_ATTEMPTS", "maxAttempts must be a positive integer.");
    return this.#store.enqueue({ task_id: taskId, target, payload: clone(payload), max_attempts: maxAttempts, state: "queued", attempt_count: 0, created_at: this.#clock() });
  }
  claimNext(workerId) {
    const worker = this.#requireLiveWorker(workerId), now = this.#clock();
    return this.#store.claimNext({ worker_id: workerId, capabilities: worker.capabilities, now, lease_expires_at: now + this.#leaseMs, lease_token: randomUUID() });
  }
  heartbeatLease({ taskId, workerId, leaseToken } = {}) {
    this.#requireLiveWorker(workerId); const now = this.#clock();
    return this.#store.heartbeatLease({ task_id: taskId, worker_id: workerId, lease_token: leaseToken, now, lease_expires_at: now + this.#leaseMs });
  }
  complete({ taskId, workerId, leaseToken, output } = {}) {
    this.#requireLiveWorker(workerId);
    return this.#store.finish({ task_id: taskId, worker_id: workerId, lease_token: leaseToken, now: this.#clock(), state: "succeeded", output: clone(output ?? null) });
  }
  fail({ taskId, workerId, leaseToken, error } = {}) {
    this.#requireLiveWorker(workerId);
    return this.#store.finish({ task_id: taskId, worker_id: workerId, lease_token: leaseToken, now: this.#clock(), state: "failed", error: clone(error ?? { code: "WORKER_FAILED", retryable: false }) });
  }
  reapExpired() { return this.#store.reapExpired({ now: this.#clock() }); }
  getTask(taskId) { return this.#store.get(taskId); }
  cancelTask(taskId) { return this.#store.cancelTask(taskId, this.#clock()); }
  #requireLiveWorker(workerId) {
    const w = this.#workers.get(workerId);
    if (!w) fail("WORKER_NOT_REGISTERED", "Worker must register before performing work.", { worker_id: workerId });
    if (this.#clock() - w.heartbeat_at > this.#workerTtlMs) fail("WORKER_HEARTBEAT_EXPIRED", "Worker heartbeat expired.", { worker_id: workerId });
    return w;
  }
}

export class InMemoryWorkerLeaseStore {
  #tasks = new Map();
  enqueue(task) {
    const existing = this.#tasks.get(task.task_id);
    if (existing) {
      if (!sameTask(existing, task)) fail("TASK_ID_CONFLICT", "Task ID was reused with a different immutable payload.", { task_id: task.task_id });
      return clone(existing);
    }
    this.#tasks.set(task.task_id, clone(task)); return clone(task);
  }
  claimNext({ worker_id, capabilities, now, lease_expires_at, lease_token }) {
    const task = [...this.#tasks.values()].filter(x => x.state === "queued" && capabilities.includes(x.target)).sort((a,b) => a.created_at-b.created_at)[0];
    if (!task) return null;
    task.state = "leased"; task.attempt_count += 1;
    task.lease = { worker_id, lease_token, expires_at: lease_expires_at, heartbeat_at: now };
    return clone(task);
  }
  heartbeatLease({ task_id, worker_id, lease_token, now, lease_expires_at }) {
    const task = this.#requireLease(task_id, worker_id, lease_token, now);
    task.lease.expires_at = lease_expires_at; task.lease.heartbeat_at = now; return clone(task);
  }
  finish({ task_id, worker_id, lease_token, now, state, output = null, error = null }) {
    const task = this.#requireLease(task_id, worker_id, lease_token, now);
    task.state = state; task.output = output; task.error = error; task.finished_at = now; delete task.lease; return clone(task);
  }
  reapExpired({ now }) {
    const requeued = [], exhausted = [];
    for (const task of this.#tasks.values()) {
      if (task.state !== "leased" || task.lease.expires_at > now) continue;
      delete task.lease;
      if (task.attempt_count >= task.max_attempts) {
        task.state = "failed"; task.error = { code: "LEASE_EXPIRED_MAX_ATTEMPTS", retryable: false }; task.finished_at = now; exhausted.push(task.task_id);
      } else { task.state = "queued"; requeued.push(task.task_id); }
    }
    return { requeued, exhausted };
  }
  get(taskId) { const task = this.#tasks.get(taskId); return task ? clone(task) : null; }
  cancelTask(taskId, now) {
    const task = this.#tasks.get(taskId);
    if (!task) fail("TASK_NOT_FOUND", "Worker task does not exist.", { task_id: taskId });
    if (task.state === "cancelled") return clone(task);
    if (!["queued", "leased"].includes(task.state)) fail("TASK_NOT_CANCELLABLE", "Only queued or leased tasks can be cancelled.", { task_id: taskId, state: task.state });
    task.state = "cancelled"; task.cancelled_at = now; delete task.lease;
    return clone(task);
  }
  #requireLease(taskId, workerId, token, now) {
    const task = this.#tasks.get(taskId);
    if (!task) fail("TASK_NOT_FOUND", "Worker task does not exist.", { task_id: taskId });
    if (task.state !== "leased" || task.lease?.worker_id !== workerId || task.lease?.lease_token !== token || task.lease.expires_at <= now) fail("LEASE_NOT_HELD", "Worker does not hold a current lease.", { task_id: taskId, worker_id: workerId });
    return task;
  }
}

/**
 * GenerationOrchestrator transport adapter that dispatches accepted jobs to
 * the worker queue. Provider execution/reporting remains a separate concern.
 */
export class WorkerQueueTransport {
  #coordinator;
  #maxAttempts;
  constructor({ coordinator, maxAttempts = 3 } = {}) {
    if (!coordinator || typeof coordinator.enqueue !== "function") fail("INVALID_WORKER_COORDINATOR", "A WorkerCoordinator is required.");
    if (!Number.isInteger(maxAttempts) || maxAttempts < 1) fail("INVALID_MAX_ATTEMPTS", "maxAttempts must be a positive integer.");
    this.#coordinator = coordinator;
    this.#maxAttempts = maxAttempts;
  }
  async submit({ job_id, attempt_count = 1, idempotency_key, target, model_profile, model_version, payload, asset_version_pins }) {
    const task = this.#coordinator.enqueue({
      taskId: job_id + ":attempt:" + attempt_count,
      target,
      maxAttempts: this.#maxAttempts,
      payload: { generation_job_id: job_id, attempt_count, idempotency_key, target, model_profile, model_version, payload: clone(payload), asset_version_pins: clone(asset_version_pins) }
    });
    return { providerJobId: "worker:" + task.task_id };
  }
  async cancel({ providerJobId } = {}) {
    if (typeof providerJobId !== "string" || !providerJobId.startsWith("worker:")) {
      fail("INVALID_PROVIDER_JOB_ID", "WorkerQueueTransport requires a worker provider job ID.");
    }
    return this.#coordinator.cancelTask(providerJobId.slice("worker:".length));
  }
}
