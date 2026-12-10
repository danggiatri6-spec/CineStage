import test from "node:test";
import assert from "node:assert/strict";
import { LtxVideoProvider } from "../src/ltx-video-provider.js";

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
  assert.match(calls[0].init.headers["Idempotency-Key"], /^cs-/);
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
