import { PromptEngineError } from "./errors.js";

const fail = (code, message, details = {}) => { throw new PromptEngineError(code, message, details); };

/**
 * Reconciles a fenced worker result into the generation job state machine.
 * Queue completion is committed first; if the following orchestrator write fails,
 * calling reconcile() again safely applies the already-committed queue result.
 */
export class WorkerResultBridge {
  #coordinator;
  #orchestrator;

  constructor({ coordinator, orchestrator } = {}) {
    if (!coordinator || typeof coordinator.complete !== "function" || typeof coordinator.fail !== "function") {
      fail("INVALID_WORKER_COORDINATOR", "WorkerResultBridge requires a WorkerCoordinator.");
    }
    if (!orchestrator || typeof orchestrator.getJob !== "function" || typeof orchestrator.recordProviderStatus !== "function") {
      fail("INVALID_ORCHESTRATOR", "WorkerResultBridge requires a GenerationOrchestrator.");
    }
    this.#coordinator = coordinator;
    this.#orchestrator = orchestrator;
  }

  complete({ taskId, workerId, leaseToken, output } = {}) {
    const task = this.#coordinator.complete({ taskId, workerId, leaseToken, output });
    return this.#reconcile(task);
  }

  fail({ taskId, workerId, leaseToken, error } = {}) {
    const task = this.#coordinator.fail({ taskId, workerId, leaseToken, error });
    return this.#reconcile(task);
  }

  reconcile(taskId) {
    const task = this.#coordinator.getTask(taskId);
    if (!task || !["succeeded", "failed"].includes(task.state)) {
      fail("WORKER_RESULT_NOT_FINAL", "Only a committed worker result can be reconciled.", { task_id: taskId });
    }
    return this.#reconcile(task);
  }

  #reconcile(task) {
    const jobId = task.payload?.generation_job_id;
    const attempt = task.payload?.attempt_count;
    if (!jobId || !Number.isInteger(attempt)) {
      fail("WORKER_TASK_LINK_MISSING", "Worker task is missing its generation job link or attempt.", { task_id: task.task_id });
    }
    const job = this.#orchestrator.getJob(jobId);
    const expectedProviderId = "worker:" + task.task_id;
    if (job.provider_job_id !== expectedProviderId || job.attempt_count !== attempt) {
      fail("WORKER_RESULT_STALE", "Worker result does not match the generation job's active attempt.", {
        task_id: task.task_id, job_id: jobId, expected_provider_job_id: job.provider_job_id,
        received_provider_job_id: expectedProviderId, job_attempt: job.attempt_count, task_attempt: attempt
      });
    }
    if (task.state === "succeeded") {
      if (job.state === "succeeded") return { task, job };
      const updated = this.#orchestrator.recordProviderStatus(jobId, { status: "succeeded", output: task.output });
      return { task, job: updated };
    }
    if (job.state === "failed" && job.error?.code === task.error?.code) return { task, job };
    const updated = this.#orchestrator.recordProviderStatus(jobId, { status: "failed", error: task.error });
    return { task, job: updated };
  }
}
