import test from "node:test";
import assert from "node:assert/strict";
import { WorkerCoordinator, InMemoryWorkerLeaseStore, WorkerQueueTransport } from "../src/worker-coordinator.js";
import { GenerationOrchestrator } from "../src/generation-orchestrator.js";
import { WorkerResultBridge } from "../src/worker-result-bridge.js";
import { GenerationWorkerRuntime } from "../src/generation-worker-runtime.js";

function fixture(provider) {
  const coordinator = new WorkerCoordinator({ store: new InMemoryWorkerLeaseStore() });
  coordinator.registerWorker({ workerId: "gpu-worker", capabilities: ["video"] });
  const engine = new GenerationOrchestrator({ transport: new WorkerQueueTransport({ coordinator }) });
  const job = engine.createJob({
    compiled: { payload: { target: "video", shot_id: "shot-1", prompt: "A slow dolly-in" }, validation: { status: "passed", findings: [] }, provenance: { shot_id: "shot-1" } },
    target: "video", modelProfile: "generic-video", idempotencyKey: "runtime-test"
  });
  engine.validateJob(job.job_id);
  return { coordinator, engine, job, runtime: new GenerationWorkerRuntime({
    coordinator, resultBridge: new WorkerResultBridge({ coordinator, orchestrator: engine }),
    providers: provider ? { video: provider } : {}
  }) };
}

test("worker runtime executes provider and reconciles successful output", async () => {
  let received;
  const { engine, job, runtime } = fixture({ generate: async input => {
    received = input;
    return { media_uri: "s3://renders/shot-1.mp4", content_type: "video/mp4" };
  }});
  const result = await runtime.executeNext("gpu-worker");
  assert.equal(result.status, "succeeded");
  assert.equal(received.task.payload.generation_job_id, job.job_id);
  assert.equal(received.idempotencyKey, "runtime-test");
  assert.equal(engine.getJob(job.job_id).state, "succeeded");
  assert.equal(engine.getJob(job.job_id).output.media_uri, "s3://renders/shot-1.mp4");
});

test("worker runtime records provider failures and preserves retryability", async () => {
  const { engine, job, runtime } = fixture({ generate: async () => {
    const error = new Error("temporary provider outage");
    error.code = "UPSTREAM_TIMEOUT"; error.retryable = true; throw error;
  }});
  const result = await runtime.executeNext("gpu-worker");
  assert.equal(result.status, "failed");
  assert.equal(engine.getJob(job.job_id).error.code, "UPSTREAM_TIMEOUT");
  assert.equal(engine.getJob(job.job_id).error.retryable, true);
});

test("worker runtime fails explicitly when target provider is not configured", async () => {
  const { engine, job, runtime } = fixture(null);
  const result = await runtime.executeNext("gpu-worker");
  assert.equal(result.status, "failed");
  assert.equal(engine.getJob(job.job_id).error.code, "PROVIDER_NOT_CONFIGURED");
});

test("worker runtime returns idle when no compatible task is queued", async () => {
  const { runtime } = fixture({ generate: async () => ({ media_uri: "unused" }) });
  await runtime.executeNext("gpu-worker");
  assert.equal((await runtime.executeNext("gpu-worker")).status, "idle");
});
