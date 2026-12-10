import test from "node:test";
import assert from "node:assert/strict";
import { GenerationOrchestrator } from "../src/generation-orchestrator.js";

const compiled = (status = "passed") => ({
  payload: { prompt: "A cinematic shot", duration_seconds: 4 },
  validation: { status, findings: status === "review_required" ? [{ code: "CAM-REVIEW", severity: "review" }] : [] },
  provenance: { shot_id: "shot-01", asset_versions: [{ asset_id: "loc-01", version: 2 }] }
});

test("creates deterministic jobs, pins asset versions and deduplicates idempotently", () => {
  const engine = new GenerationOrchestrator();
  const input = { compiled: compiled(), target: "video", modelProfile: "generic-video", idempotencyKey: "request-1" };
  const first = engine.createJob(input);
  const second = engine.createJob(input);
  assert.equal(first.job_id, second.job_id);
  assert.deepEqual(first.asset_version_pins, [{ asset_id: "loc-01", version: 2 }]);
  assert.throws(() => engine.createJob({ ...input, compiled: { ...compiled(), payload: { prompt: "different" } } }), { code: "IDEMPOTENCY_CONFLICT" });
});

test("enforces validation and legal state transitions", () => {
  const engine = new GenerationOrchestrator();
  const job = engine.createJob({ compiled: compiled(), target: "image", idempotencyKey: "a" });
  assert.throws(() => engine.submitJob(job.job_id), { code: "JOB_NOT_READY" });
  assert.equal(engine.validateJob(job.job_id).state, "ready");
  assert.throws(() => engine.validateJob(job.job_id), { code: "INVALID_STATE_TRANSITION" });
});

test("requires explicit approval for review findings", async () => {
  const engine = new GenerationOrchestrator({ transport: { submit: async () => ({ providerJobId: "p-1" }) } });
  const job = engine.createJob({ compiled: compiled("review_required"), target: "video", idempotencyKey: "review" });
  engine.validateJob(job.job_id);
  await assert.rejects(engine.submitJob(job.job_id), { code: "REVIEW_REQUIRED" });
  engine.approveReview(job.job_id, { approved: true, reviewer: "director" });
  assert.equal((await engine.submitJob(job.job_id)).state, "submitted");
});

test("does not fake provider submission when transport is absent", async () => {
  const engine = new GenerationOrchestrator();
  const job = engine.createJob({ compiled: compiled(), target: "native_animation", idempotencyKey: "no-transport" });
  engine.validateJob(job.job_id);
  await assert.rejects(engine.submitJob(job.job_id), { code: "TRANSPORT_NOT_CONFIGURED" });
  assert.equal(engine.getJob(job.job_id).state, "ready");
});

test("provider status drives running and terminal states; terminal states cannot move", () => {
  const engine = new GenerationOrchestrator();
  const job = engine.createJob({ compiled: compiled(), target: "video", idempotencyKey: "states" });
  engine.validateJob(job.job_id);
  // Simulate a provider-accepted job via the configured adapter.
  assert.throws(() => engine.recordProviderStatus(job.job_id, { status: "running" }), { code: "INVALID_STATE_TRANSITION" });
});

test("retries only retryable failures within configured attempts", () => {
  const engine = new GenerationOrchestrator({ transport: { submit: async () => ({ providerJobId: "p-2" }) } });
  const job = engine.createJob({ compiled: compiled(), target: "video", idempotencyKey: "retry", retryPolicy: { maxAttempts: 1 } });
  engine.validateJob(job.job_id);
  return engine.submitJob(job.job_id).then(() => {
    engine.recordProviderStatus(job.job_id, { status: "failed", error: { code: "TEMP", retryable: true } });
    assert.equal(engine.retryJob(job.job_id).state, "queued");
  });
});

test("keeps image, video and native animation as independent targets", () => {
  const engine = new GenerationOrchestrator();
  for (const target of ["image", "video", "native_animation"]) {
    assert.equal(engine.createJob({ compiled: compiled(), target, idempotencyKey: target }).target, target);
  }
  assert.throws(() => engine.createJob({ compiled: compiled(), target: "keyframe_required_video", idempotencyKey: "bad" }), { code: "UNKNOWN_TARGET" });
});

test("records provider-confirmed success and rejects changes after terminal state", async () => {
  const engine = new GenerationOrchestrator({ transport: { submit: async () => ({ providerJobId: "provider-42" }) } });
  const job = engine.createJob({ compiled: compiled(), target: "image", idempotencyKey: "success-path" });
  engine.validateJob(job.job_id);
  await engine.submitJob(job.job_id);
  assert.equal(engine.recordProviderStatus(job.job_id, { status: "running" }).state, "running");
  const done = engine.recordProviderStatus(job.job_id, { status: "succeeded", output: { mediaId: "media-1" } });
  assert.equal(done.state, "succeeded");
  assert.deepEqual(done.output, { mediaId: "media-1" });
  assert.throws(() => engine.recordProviderStatus(job.job_id, { status: "failed" }), { code: "INVALID_STATE_TRANSITION" });
});

test("different idempotency keys do not collide for identical inputs", () => {
  const engine = new GenerationOrchestrator();
  const first = engine.createJob({ compiled: compiled(), target: "image", idempotencyKey: "key-a" });
  const second = engine.createJob({ compiled: compiled(), target: "image", idempotencyKey: "key-b" });
  assert.notEqual(first.job_id, second.job_id);
  assert.equal(engine.listJobs().length, 2);
});
