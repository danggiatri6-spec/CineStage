import test from "node:test";
import assert from "node:assert/strict";
import { LtxVideoProvider } from "../src/ltx-video-provider.js";
import { InMemoryLtxJobStore } from "../src/ltx-job-store.js";

function response(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}
function task({ image = false } = {}) {
  return {
    task_id: "gen_test:attempt:1",
    target: "video",
    payload: {
      payload: {
        target: "video", shot_id: "shot-01",
        initial_state: { assets: [{ asset_id: "hero", asset_type: "character", version: 1, facts: { description: "A detective in a dark coat" } }] },
        performance: { action: "Turns toward the window" },
        camera: { motion: "slow dolly in" },
        timing: { duration_seconds: 8, fps: 24, beats: [] },
        audio_sync: {},
        references: image ? [{ asset_id: "location", asset_version: 1, kind: "image", status: "approved", uri: "https://assets.example/room.png" }] : []
      }
    }
  };
}
test("LTX provider submits text-to-video, polls async job, and persists output", async () => {
  const calls = [];
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1, timeoutMs: 1000,
    outputStore: { putFromUrl: async input => { calls.push({ store: input }); return { uri: "s3://cinestage/renders/shot-01.mp4" }; } },
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      if (init.method === "POST") return response({ id: "ltx-job-1" }, 202);
      return response({ id: "ltx-job-1", status: "completed", result: { video_url: "https://signed.example/video.mp4", duration: 8 } });
    }
  });
  const output = await provider.generate({ task: task(), idempotencyKey: "job-key" });
  assert.equal(calls[0].url, "https://api.ltx.io/v2/text-to-video");
  assert.equal(calls[0].init.headers.Authorization, "Bearer test-key");
  assert.equal(calls[0].init.headers["Idempotency-Key"], "job-key");
  assert.equal(output.media_uri, "s3://cinestage/renders/shot-01.mp4");
  assert.equal(calls[1].url, "https://api.ltx.io/v2/text-to-video/ltx-job-1");
  assert.equal(calls[2].store.url, "https://signed.example/video.mp4");
});

test("LTX provider selects image-to-video when an approved image reference exists", async () => {
  const calls = [];
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1,
    outputStore: { putFromUrl: async () => ({ uri: "file:///renders/shot.mp4" }) },
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return init.method === "POST"
        ? response({ id: "image-job" }, 202)
        : response({ status: "completed", result: { video_url: "https://signed.example/shot.mp4" } });
    }
  });
  await provider.generate({ task: task({ image: true }) });
  assert.equal(calls[0].url, "https://api.ltx.io/v2/image-to-video");
  assert.equal(JSON.parse(calls[0].init.body).image_uri, "https://assets.example/room.png");
});

test("LTX provider classifies transient HTTP errors as retryable", async () => {
  const provider = new LtxVideoProvider({
    apiKey: "test-key", outputStore: { putFromUrl: async () => ({ uri: "unused" }) },
    fetchImpl: async () => response({ error: { type: "rate_limit_error", message: "Slow down" } }, 429)
  });
  await assert.rejects(provider.generate({ task: task() }), error => {
    assert.equal(error.code, "rate_limit_error");
    assert.equal(error.retryable, true);
    return true;
  });
});

test("LTX provider rejects malformed tasks and missing durable output", async () => {
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1,
    outputStore: { putFromUrl: async () => ({}) },
    fetchImpl: async (_url, init) => init.method === "POST"
      ? response({ id: "job" }, 202)
      : response({ status: "completed", result: { video_url: "https://signed.example/video.mp4" } })
  });
  await assert.rejects(provider.generate({ task: { target: "image" } }), { code: "LTX_VIDEO_TASK_REQUIRED" });
  await assert.rejects(provider.generate({ task: task() }), { code: "LTX_OUTPUT_PERSIST_FAILED" });
});

test("LTX provider rejects model settings outside the official support matrix", () => {
  assert.throws(() => new LtxVideoProvider({
    apiKey: "test-key", durationSeconds: 12,
    outputStore: { putFromUrl: async () => ({ uri: "unused" }) }
  }), { code: "LTX_DURATION_UNSUPPORTED" });
  assert.throws(() => new LtxVideoProvider({
    apiKey: "test-key", model: "ltx-2-3-pro",
    outputStore: { putFromUrl: async () => ({ uri: "unused" }) }
  }), { code: "LTX_MODEL_UNSUPPORTED" });
});

test("LTX provider uploads a private scene reference before image-to-video", async () => {
  const calls = [];
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1,
    mediaResolver: async ref => ({ body: new Uint8Array([1, 2, 3]), filename: "scene.png", contentType: "image/png", referenceId: ref.reference_id }),
    mediaUploader: { upload: async media => { calls.push({ upload: media }); return { uri: "ltx://bucket/uploads/scene-1" }; } },
    outputStore: { putFromUrl: async () => ({ uri: "s3://cinestage/shot.mp4" }) },
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return init.method === "POST"
        ? response({ id: "private-image-job" }, 202)
        : response({ status: "completed", result: { video_url: "https://signed.example/video.mp4" } });
    }
  });
  const privateTask = task({ image: true });
  privateTask.payload.payload.references[0].uri = "asset://scene/room/v1";
  await provider.generate({ task: privateTask });
  assert.equal(calls[0].upload.referenceId, "location");
  assert.equal(calls[1].url, "https://api.ltx.io/v2/image-to-video");
  assert.equal(JSON.parse(calls[1].init.body).image_uri, "ltx://bucket/uploads/scene-1");
});

test("LTX provider refuses inaccessible private references without resolver", async () => {
  const provider = new LtxVideoProvider({
    apiKey: "test-key", outputStore: { putFromUrl: async () => ({ uri: "unused" }) },
    fetchImpl: async () => response({})
  });
  const privateTask = task({ image: true });
  privateTask.payload.payload.references[0].uri = "asset://scene/room/v1";
  await assert.rejects(provider.generate({ task: privateTask }), { code: "LTX_IMAGE_REFERENCE_NOT_ACCESSIBLE" });
});

test("LTX provider retries transient polling errors without resubmitting the paid job", async () => {
  let submits = 0;
  let polls = 0;
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1, pollRetryAttempts: 2, pollRetryBaseMs: 1,
    outputStore: { putFromUrl: async () => ({ uri: "s3://cinestage/retry-shot.mp4" }) },
    fetchImpl: async (_url, init) => {
      if (init.method === "POST") { submits += 1; return response({ id: "single-job" }, 202); }
      polls += 1;
      if (polls === 1) return response({ error: { type: "api_error", message: "Temporary outage" } }, 503);
      return response({ status: "completed", result: { video_url: "https://signed.example/retry.mp4" } });
    }
  });
  const output = await provider.generate({ task: task() });
  assert.equal(output.provider_job_id, "single-job");
  assert.equal(submits, 1);
  assert.equal(polls, 2);
});

test("LTX provider rejects invalid caller idempotency keys", async () => {
  const provider = new LtxVideoProvider({
    apiKey: "test-key", outputStore: { putFromUrl: async () => ({ uri: "unused" }) },
    fetchImpl: async () => { throw new Error("submit must not be called"); }
  });
  await assert.rejects(provider.generate({ task: task(), idempotencyKey: "x".repeat(256) }), {
    code: "LTX_IDEMPOTENCY_KEY_INVALID"
  });
});


test("LTX provider stops polling when its worker abort signal fires", async () => {
  const controller = new AbortController();
  let polls = 0;
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 100, timeoutMs: 1000,
    outputStore: { putFromUrl: async () => ({ uri: "s3://unused" }) },
    fetchImpl: async (_url, init) => {
      if (init.method === "POST") return response({ id: "abort-job" }, 202);
      polls += 1;
      return response({ status: "processing" });
    }
  });
  const pending = provider.generate({ task: task(), signal: controller.signal });
  setTimeout(() => controller.abort(new Error("lease cancelled")), 10);
  await assert.rejects(pending, { code: "LTX_ABORTED" });
  assert.equal(polls, 0);
});


test("LTX provider resumes a persisted provider job without submitting twice", async () => {
  const jobStore = new InMemoryLtxJobStore();
  let submissions = 0;
  let polls = 0;
  let firstPolls = 0;
  const makeProvider = fetchImpl => new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1, timeoutMs: 8, jobStore,
    outputStore: { putFromUrl: async () => ({ uri: "s3://cinestage/resumed.mp4" }) },
    fetchImpl
  });
  const first = makeProvider(async (_url, init) => {
    if (init.method === "POST") { submissions += 1; return response({ id: "persisted-ltx-job" }, 202); }
    polls += 1;
    firstPolls += 1;
    return response({ status: "processing" });
  });
  await assert.rejects(first.generate({ task: task() }), { code: "LTX_POLL_TIMEOUT" });
  const second = makeProvider(async (url, init) => {
    if (init.method === "POST") { submissions += 1; return response({ id: "unexpected-new-job" }, 202); }
    polls += 1;
    assert.match(url, /persisted-ltx-job$/);
    return response({ status: "completed", result: { video_url: "https://signed.example/resumed.mp4" } });
  });
  const output = await second.generate({ task: task() });
  assert.equal(output.provider_job_id, "persisted-ltx-job");
  assert.equal(submissions, 1);
  assert.equal(polls, firstPolls + 1);
});


test("LTX recovery rejects a changed caller idempotency key for the same task", async () => {
  const jobStore = new InMemoryLtxJobStore();
  const makeProvider = fetchImpl => new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1, timeoutMs: 6, jobStore,
    outputStore: { putFromUrl: async () => ({ uri: "s3://cinestage/unused.mp4" }) },
    fetchImpl
  });
  const first = makeProvider(async (_url, init) => init.method === "POST"
    ? response({ id: "stable-provider-job" }, 202)
    : response({ status: "processing" }));
  await assert.rejects(first.generate({ task: task(), idempotencyKey: "stable-key" }), { code: "LTX_POLL_TIMEOUT" });
  let submittedAgain = false;
  const second = makeProvider(async (_url, init) => {
    if (init.method === "POST") submittedAgain = true;
    return response({});
  });
  await assert.rejects(second.generate({ task: task(), idempotencyKey: "different-key" }), {
    code: "LTX_JOB_REQUEST_CONFLICT"
  });
  assert.equal(submittedAgain, false);
});


test("LTX staged submit returns after acceptance without polling or downloading", async () => {
  const calls = [];
  const provider = new LtxVideoProvider({
    apiKey: "test-key", pollIntervalMs: 1,
    outputStore: { putFromUrl: async () => { throw new Error("must not download in submit stage"); } },
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return response({ id: "staged-job" }, 202);
    }
  });
  const submitted = await provider.submit({ task: task(), idempotencyKey: "staged-key" });
  assert.equal(submitted.provider_job_id, "staged-job");
  assert.equal(submitted.status, "submitted");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].init.method, "POST");
});

test("LTX staged poll and result persistence are independently callable", async () => {
  let polls = 0;
  const stored = [];
  const provider = new LtxVideoProvider({
    apiKey: "test-key",
    outputStore: { putFromUrl: async input => { stored.push(input); return { uri: "s3://cinestage/staged.mp4" }; } },
    fetchImpl: async (_url, init) => {
      if (init.method === "POST") return response({ id: "staged-job" }, 202);
      polls += 1;
      return polls === 1
        ? response({ status: "processing" })
        : response({ status: "completed", result: { video_url: "https://signed.example/staged.mp4", duration: 8 } });
    }
  });
  await provider.submit({ task: task() });
  const pending = await provider.poll({ task: task(), providerJobId: "staged-job" });
  assert.equal(pending.status, "processing");
  assert.equal(stored.length, 0);
  const completed = await provider.poll({ task: task(), providerJobId: "staged-job" });
  assert.equal(completed.status, "completed");
  const output = await provider.persistResult({
    task: task(), providerJobId: "staged-job", result: completed.result
  });
  assert.equal(output.media_uri, "s3://cinestage/staged.mp4");
  assert.equal(stored.length, 1);
});


test("LTX staged polling rejects a provider job not bound to the supplied task", async () => {
  let requests = 0;
  const provider = new LtxVideoProvider({
    apiKey: "test-key",
    outputStore: { putFromUrl: async () => ({ uri: "unused" }) },
    fetchImpl: async () => { requests += 1; return response({ status: "processing" }); }
  });
  await assert.rejects(provider.poll({ task: task(), providerJobId: "foreign-job" }), {
    code: "LTX_PROVIDER_JOB_NOT_BOUND"
  });
  assert.equal(requests, 0);
});


test("LTX staged polling rejects a changed shot payload even when the task ID is reused", async () => {
  let requests = 0;
  const provider = new LtxVideoProvider({
    apiKey: "test-key",
    outputStore: { putFromUrl: async () => ({ uri: "unused" }) },
    fetchImpl: async (_url, init) => {
      requests += 1;
      return init.method === "POST" ? response({ id: "bound-job" }, 202) : response({ status: "processing" });
    }
  });
  await provider.submit({ task: task() });
  const changed = task();
  changed.payload.payload.performance.action = "Walks away from the window";
  await assert.rejects(provider.poll({ task: changed, providerJobId: "bound-job" }), {
    code: "LTX_PROVIDER_JOB_NOT_BOUND"
  });
  assert.equal(requests, 1);
});


test("LTX result persistence rejects an unbound provider job before downloading", async () => {
  let downloads = 0;
  const provider = new LtxVideoProvider({
    apiKey: "test-key",
    outputStore: { putFromUrl: async () => { downloads += 1; return { uri: "s3://unused" }; } },
    fetchImpl: async () => response({})
  });
  await assert.rejects(provider.persistResult({
    task: task(), providerJobId: "foreign-job",
    result: { video_url: "https://signed.example/foreign.mp4" }
  }), { code: "LTX_PROVIDER_JOB_NOT_BOUND" });
  assert.equal(downloads, 0);
});
