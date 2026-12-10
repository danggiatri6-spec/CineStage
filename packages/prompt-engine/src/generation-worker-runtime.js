import { PromptEngineError } from "./errors.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };

/**
 * Executes one leased generation task through an injected provider adapter.
 * Adapters implement generate({ task, idempotencyKey, signal }) and return a durable
 * output descriptor (normally an object-storage URI plus metadata).
 */
export class GenerationWorkerRuntime {
  #coordinator;
  #bridge;
  #providers;
  #heartbeatIntervalMs;

  constructor({ coordinator, resultBridge, providers = {}, heartbeatIntervalMs = 10_000 } = {}) {
    if (!coordinator || typeof coordinator.claimNext !== "function" || typeof coordinator.heartbeatWorker !== "function") {
      fail("INVALID_WORKER_COORDINATOR", "GenerationWorkerRuntime requires a WorkerCoordinator.");
    }
    if (!resultBridge || typeof resultBridge.complete !== "function" || typeof resultBridge.fail !== "function") {
      fail("INVALID_RESULT_BRIDGE", "GenerationWorkerRuntime requires a WorkerResultBridge.");
    }
    for (const target of ["image", "video", "native_animation"]) {
      if (providers[target] != null && typeof providers[target].generate !== "function") {
        fail("INVALID_PROVIDER_ADAPTER", "Provider adapter must implement generate().", { target });
      }
    }
    if (!Number.isFinite(heartbeatIntervalMs) || heartbeatIntervalMs < 1) {
      fail("INVALID_HEARTBEAT_INTERVAL", "heartbeatIntervalMs must be a positive finite number.");
    }
    this.#coordinator = coordinator;
    this.#bridge = resultBridge;
    this.#providers = { ...providers };
    this.#heartbeatIntervalMs = heartbeatIntervalMs;
  }

  async executeNext(workerId) {
    this.#coordinator.heartbeatWorker(workerId);
    const task = this.#coordinator.claimNext(workerId);
    if (!task) return { status: "idle", task: null, job: null };
    const provider = this.#providers[task.target];
    if (!provider) {
      const error = { code: "PROVIDER_NOT_CONFIGURED", retryable: false, target: task.target };
      const result = this.#bridge.fail({
        taskId: task.task_id, workerId, leaseToken: task.lease.lease_token, error
      });
      return { status: "failed", ...result };
    }
    let output;
    let heartbeatError = null;
    const abortController = new AbortController();
    const heartbeat = () => {
      try {
        this.#coordinator.heartbeatWorker(workerId);
        this.#coordinator.heartbeatLease({
          taskId: task.task_id, workerId, leaseToken: task.lease.lease_token
        });
      } catch (error) {
        heartbeatError = error;
        abortController.abort(error);
      }
    };
    const timer = setInterval(heartbeat, this.#heartbeatIntervalMs);
    try {
      output = await provider.generate({
        task: structuredClone(task),
        idempotencyKey: task.payload?.idempotency_key,
        signal: abortController.signal
      });
      if (heartbeatError) throw heartbeatError;
      if (!output || typeof output !== "object") {
        fail("INVALID_PROVIDER_OUTPUT", "Provider generate() must return an output descriptor object.", { target: task.target });
      }
    } catch (cause) {
      if (heartbeatError) throw heartbeatError;
      const error = {
        code: cause?.code ?? "PROVIDER_EXECUTION_FAILED",
        message: cause?.message ?? String(cause),
        retryable: cause?.retryable === true
      };
      const result = this.#bridge.fail({
        taskId: task.task_id, workerId, leaseToken: task.lease.lease_token, error
      });
      return { status: "failed", ...result };
    } finally {
      clearInterval(timer);
    }
    const latestTask = this.#coordinator.getTask(task.task_id);
    if (latestTask?.state !== "leased" || latestTask.lease?.lease_token !== task.lease.lease_token) {
      fail("WORKER_LEASE_LOST", "Worker task was cancelled or its lease was lost before result commit.", { task_id: task.task_id });
    }
    const result = this.#bridge.complete({
      taskId: task.task_id, workerId, leaseToken: task.lease.lease_token, output
    });
    return { status: "succeeded", ...result };
  }
}
