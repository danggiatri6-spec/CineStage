import test from "node:test";
import assert from "node:assert/strict";
import { WorkerCoordinator, InMemoryWorkerLeaseStore, WorkerQueueTransport } from "../src/worker-coordinator.js";
import { GenerationOrchestrator } from "../src/generation-orchestrator.js";
import { WorkerResultBridge } from "../src/worker-result-bridge.js";
function setup() {
  let now = 1000; const store = new InMemoryWorkerLeaseStore();
  const coordinator = new WorkerCoordinator({ store, clock: () => now, leaseMs: 100, workerTtlMs: 250 });
  return { coordinator, store, advance: ms => { now += ms; } };
}
test("claims only compatible tasks and completes with lease token", () => {
  const { coordinator, store } = setup();
  coordinator.registerWorker({ workerId: "gpu-a", capabilities: ["image"] });
  coordinator.enqueue({ taskId: "v1", target: "video", payload: {} });
  coordinator.enqueue({ taskId: "i1", target: "image", payload: {} });
  const lease = coordinator.claimNext("gpu-a"); assert.equal(lease.task_id, "i1");
  assert.equal(coordinator.claimNext("gpu-a"), null);
  assert.equal(coordinator.complete({ taskId: "i1", workerId: "gpu-a", leaseToken: store.get("i1").lease.lease_token }).state, "succeeded");
});
test("reaps expired leases and rejects stale worker writes", () => {
  const { coordinator, store, advance } = setup();
  coordinator.registerWorker({ workerId: "w", capabilities: ["video"] });
  coordinator.enqueue({ taskId: "v1", target: "video", payload: {}, maxAttempts: 2 });
  const first = coordinator.claimNext("w"); advance(101);
  assert.deepEqual(coordinator.reapExpired(), { requeued: ["v1"], exhausted: [] });
  assert.throws(() => coordinator.complete({ taskId: "v1", workerId: "w", leaseToken: first.lease.lease_token }), { code: "LEASE_NOT_HELD" });
  assert.equal(coordinator.claimNext("w").attempt_count, 2); advance(101);
  assert.deepEqual(coordinator.reapExpired(), { requeued: [], exhausted: ["v1"] });
  assert.equal(store.get("v1").state, "failed");
});
test("lease heartbeat extends expiry but cannot revive an expired lease", () => {
  const { coordinator, advance } = setup();
  coordinator.registerWorker({ workerId: "w", capabilities: ["native_animation"] });
  coordinator.enqueue({ taskId: "a1", target: "native_animation", payload: {} });
  const lease = coordinator.claimNext("w"); advance(60);
  assert.equal(coordinator.heartbeatLease({ taskId: "a1", workerId: "w", leaseToken: lease.lease.lease_token }).state, "leased");
  advance(101);
  assert.throws(() => coordinator.heartbeatLease({ taskId: "a1", workerId: "w", leaseToken: lease.lease.lease_token }), { code: "LEASE_NOT_HELD" });
});
test("expired worker heartbeat blocks further operations", () => {
  const { coordinator, advance } = setup();
  coordinator.registerWorker({ workerId: "w", capabilities: ["image"] }); advance(251);
  assert.throws(() => coordinator.claimNext("w"), { code: "WORKER_HEARTBEAT_EXPIRED" });
});
test("rejects invalid capabilities and duplicate task IDs", () => {
  const { coordinator } = setup();
  assert.throws(() => coordinator.registerWorker({ workerId: "bad", capabilities: ["audio"] }), { code: "INVALID_WORKER_CAPABILITIES" });
  const original = coordinator.enqueue({ taskId: "same", target: "image", payload: { prompt: "same" } });
  const repeated = coordinator.enqueue({ taskId: "same", target: "image", payload: { prompt: "same" } });
  assert.deepEqual(repeated, original);
  assert.throws(() => coordinator.enqueue({ taskId: "same", target: "image", payload: { prompt: "different" } }), { code: "TASK_ID_CONFLICT" });
});

test("GenerationOrchestrator submits jobs into the capability-aware worker queue", async () => {
  const store = new InMemoryWorkerLeaseStore();
  const coordinator = new WorkerCoordinator({ store });
  coordinator.registerWorker({ workerId: "video-worker", capabilities: ["video"] });
  const engine = new GenerationOrchestrator({ transport: new WorkerQueueTransport({ coordinator }) });
  const job = engine.createJob({
    compiled: {
      payload: { prompt: "A slow dolly-in", duration_seconds: 5 },
      validation: { status: "passed", findings: [] },
      provenance: { shot_id: "shot-bridge-1", asset_versions: [{ asset_id: "loc-1", version: 3 }] }
    },
    target: "video", modelProfile: "generic-video", idempotencyKey: "bridge-1"
  });
  engine.validateJob(job.job_id);
  const submitted = await engine.submitJob(job.job_id);
  assert.equal(submitted.state, "submitted");
  assert.equal(submitted.provider_job_id, "worker:" + job.job_id + ":attempt:1");
  const task = coordinator.claimNext("video-worker");
  assert.equal(task.task_id, job.job_id + ":attempt:1");
  assert.equal(task.payload.generation_job_id, job.job_id);
  assert.deepEqual(task.payload.asset_version_pins, [{ asset_id: "loc-1", version: 3 }]);
});

test("worker transport creates a distinct queue task for each orchestrator retry", async () => {
  const store = new InMemoryWorkerLeaseStore();
  const coordinator = new WorkerCoordinator({ store });
  coordinator.registerWorker({ workerId: "img-worker", capabilities: ["image"] });
  let providerAttempt = 0;
  const engine = new GenerationOrchestrator({ transport: new WorkerQueueTransport({ coordinator }) });
  const job = engine.createJob({
    compiled: { payload: { prompt: "Portrait" }, validation: { status: "passed", findings: [] }, provenance: { shot_id: "s-retry" } },
    target: "image", idempotencyKey: "retry-bridge", retryPolicy: { maxAttempts: 1 }
  });
  engine.validateJob(job.job_id);
  const first = await engine.submitJob(job.job_id);
  assert.equal(first.provider_job_id, "worker:" + job.job_id + ":attempt:1");
  const firstTask = coordinator.claimNext("img-worker");
  coordinator.fail({ taskId: firstTask.task_id, workerId: "img-worker", leaseToken: firstTask.lease.lease_token, error: { code: "TEMP", retryable: true } });
  engine.recordProviderStatus(job.job_id, { status: "failed", error: { code: "TEMP", retryable: true } });
  engine.retryJob(job.job_id);
  engine.validateJob(job.job_id);
  const second = await engine.submitJob(job.job_id);
  assert.equal(second.provider_job_id, "worker:" + job.job_id + ":attempt:2");
  assert.equal(coordinator.claimNext("img-worker").task_id, job.job_id + ":attempt:2");
});

test("worker result bridge updates the generation job after a fenced completion", async () => {
  const store = new InMemoryWorkerLeaseStore();
  const coordinator = new WorkerCoordinator({ store });
  coordinator.registerWorker({ workerId: "render-worker", capabilities: ["video"] });
  const engine = new GenerationOrchestrator({ transport: new WorkerQueueTransport({ coordinator }) });
  const job = engine.createJob({
    compiled: { payload: { prompt: "Tracking shot" }, validation: { status: "passed", findings: [] }, provenance: { shot_id: "bridge-result" } },
    target: "video", idempotencyKey: "bridge-result-key"
  });
  engine.validateJob(job.job_id);
  await engine.submitJob(job.job_id);
  const lease = coordinator.claimNext("render-worker");
  const bridge = new WorkerResultBridge({ coordinator, orchestrator: engine });
  const result = bridge.complete({
    taskId: lease.task_id, workerId: "render-worker", leaseToken: lease.lease.lease_token,
    output: { media_uri: "file:///renders/shot-1.mp4", duration_seconds: 5 }
  });
  assert.equal(result.task.state, "succeeded");
  assert.equal(result.job.state, "succeeded");
  assert.deepEqual(engine.getJob(job.job_id).output, { media_uri: "file:///renders/shot-1.mp4", duration_seconds: 5 });
  assert.equal(bridge.reconcile(lease.task_id).job.state, "succeeded");
});

test("worker result bridge records retryable failures on the generation job", async () => {
  const store = new InMemoryWorkerLeaseStore();
  const coordinator = new WorkerCoordinator({ store });
  coordinator.registerWorker({ workerId: "render-worker", capabilities: ["image"] });
  const engine = new GenerationOrchestrator({ transport: new WorkerQueueTransport({ coordinator }) });
  const job = engine.createJob({
    compiled: { payload: { prompt: "Key art" }, validation: { status: "passed", findings: [] }, provenance: { shot_id: "bridge-failure" } },
    target: "image", idempotencyKey: "bridge-failure-key"
  });
  engine.validateJob(job.job_id);
  await engine.submitJob(job.job_id);
  const lease = coordinator.claimNext("render-worker");
  const bridge = new WorkerResultBridge({ coordinator, orchestrator: engine });
  const result = bridge.fail({
    taskId: lease.task_id, workerId: "render-worker", leaseToken: lease.lease.lease_token,
    error: { code: "PROVIDER_TIMEOUT", retryable: true }
  });
  assert.equal(result.task.state, "failed");
  assert.equal(result.job.state, "failed");
  assert.equal(engine.getJob(job.job_id).error.code, "PROVIDER_TIMEOUT");
});

test("orchestrator cancellation propagates to a queued worker task", async () => {
  const store = new InMemoryWorkerLeaseStore();
  const coordinator = new WorkerCoordinator({ store });
  const engine = new GenerationOrchestrator({ transport: new WorkerQueueTransport({ coordinator }) });
  const job = engine.createJob({
    compiled: { payload: { prompt: "Cancel me" }, validation: { status: "passed", findings: [] }, provenance: { shot_id: "cancel-shot" } },
    target: "image", idempotencyKey: "cancel-key"
  });
  engine.validateJob(job.job_id);
  await engine.submitJob(job.job_id);
  const cancelled = await engine.cancelJob(job.job_id);
  assert.equal(cancelled.state, "cancelled");
  assert.equal(store.get(job.job_id + ":attempt:1").state, "cancelled");
});
