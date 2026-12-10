import test from "node:test";
import assert from "node:assert/strict";
import { ProviderJobCoordinator, InMemoryProviderJobStore } from "../src/provider-job-coordinator.js";

function setup() {
  let now = 1000;
  const coordinator = new ProviderJobCoordinator({ store: new InMemoryProviderJobStore(), clock: () => now, leaseMs: 100 });
  return { coordinator, advance: ms => { now += ms; } };
}
test("provider submit record becomes a separately claimable poll phase", () => {
  const { coordinator } = setup();
  coordinator.recordSubmitted({ jobId: "g1", taskId: "g1:attempt:1", provider: "ltx", providerJobId: "ltx-1", task: { shot_id: "s1" } });
  const claim = coordinator.claimDue({ workerId: "poller" });
  assert.equal(claim.state, "poll_leased");
  assert.equal(claim.phase, "poll");
  assert.equal(claim.provider_job_id, "ltx-1");
});
test("pending provider jobs release their lease and become due later", () => {
  const { coordinator, advance } = setup();
  coordinator.recordSubmitted({ jobId: "g2", taskId: "g2:attempt:1", provider: "ltx", providerJobId: "ltx-2", task: {} });
  const lease = coordinator.claimDue({ workerId: "poller" });
  const queued = coordinator.scheduleNextPoll({ jobId: "g2", workerId: "poller", leaseToken: lease.lease.token, delayMs: 500, status: "processing" });
  assert.equal(queued.state, "poll_queued");
  assert.equal(queued.lease, null);
  assert.equal(coordinator.claimDue({ workerId: "poller" }), null);
  advance(500);
  assert.equal(coordinator.claimDue({ workerId: "poller" }).state, "poll_leased");
});
test("completed provider job moves to independent persistence phase", () => {
  const { coordinator } = setup();
  coordinator.recordSubmitted({ jobId: "g3", taskId: "g3:attempt:1", provider: "ltx", providerJobId: "ltx-3", task: {} });
  const poll = coordinator.claimDue({ workerId: "poller" });
  const persist = coordinator.enqueuePersistence({ jobId: "g3", workerId: "poller", leaseToken: poll.lease.token, result: { video_url: "https://signed.example/v.mp4" } });
  assert.equal(persist.state, "persist_queued");
  const download = coordinator.claimDue({ workerId: "result-worker", phases: ["persist"] });
  assert.equal(download.phase, "persist");
  const done = coordinator.completePersistence({ jobId: "g3", workerId: "result-worker", leaseToken: download.lease.token, output: { media_uri: "s3://cinestage/v.mp4" } });
  assert.equal(done.state, "succeeded");
});
test("stale provider phase workers cannot write after lease expiry and recovery", () => {
  const { coordinator, advance } = setup();
  coordinator.recordSubmitted({ jobId: "g4", taskId: "g4:attempt:1", provider: "ltx", providerJobId: "ltx-4", task: {} });
  const first = coordinator.claimDue({ workerId: "poller-a" });
  advance(101);
  assert.deepEqual(coordinator.reapExpired(), { requeued: ["g4"], failed: [] });
  assert.throws(() => coordinator.scheduleNextPoll({ jobId: "g4", workerId: "poller-a", leaseToken: first.lease.token, delayMs: 1 }), { code: "PROVIDER_PHASE_LEASE_NOT_HELD" });
  assert.equal(coordinator.claimDue({ workerId: "poller-b" }).lease.worker_id, "poller-b");
});
test("provider job identity is immutable and duplicate submit records are idempotent", () => {
  const { coordinator } = setup();
  const input = { jobId: "g5", taskId: "g5:attempt:1", provider: "ltx", providerJobId: "ltx-5", task: { shot_id: "s5" } };
  const first = coordinator.recordSubmitted(input);
  assert.deepEqual(coordinator.recordSubmitted(input), first);
  assert.throws(() => coordinator.recordSubmitted({ ...input, providerJobId: "other" }), { code: "PROVIDER_JOB_CONFLICT" });
});


test("provider scheduler rejects task snapshot drift for an existing local job", () => {
  const { coordinator } = setup();
  const original = { jobId: "g6", taskId: "g6:attempt:1", provider: "ltx", providerJobId: "ltx-6", task: { shot_id: "s6", action: "turns left" } };
  coordinator.recordSubmitted(original);
  assert.throws(() => coordinator.recordSubmitted({ ...original, task: { shot_id: "s6", action: "turns right" } }), {
    code: "PROVIDER_JOB_CONFLICT"
  });
});
test("provider scheduler validates retry delay and rejects expired persistence leases", () => {
  const { coordinator, advance } = setup();
  coordinator.recordSubmitted({ jobId: "g7", taskId: "g7:attempt:1", provider: "ltx", providerJobId: "ltx-7", task: {} });
  const poll = coordinator.claimDue({ workerId: "p" });
  assert.throws(() => coordinator.failPhase({ jobId: "g7", workerId: "p", leaseToken: poll.lease.token, retryable: true, retryDelayMs: -1 }), {
    code: "PROVIDER_RETRY_DELAY_INVALID"
  });
  coordinator.enqueuePersistence({ jobId: "g7", workerId: "p", leaseToken: poll.lease.token, result: { video_url: "https://signed.example/v.mp4" } });
  const persist = coordinator.claimDue({ workerId: "r", phases: ["persist"] });
  advance(101);
  assert.throws(() => coordinator.completePersistence({ jobId: "g7", workerId: "r", leaseToken: persist.lease.token, output: { media_uri: "s3://x" } }), {
    code: "PROVIDER_PHASE_LEASE_NOT_HELD"
  });
});
