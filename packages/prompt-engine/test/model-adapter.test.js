import test from "node:test";
import assert from "node:assert/strict";
import { adaptVideoPrompt, MODEL_PROFILES, PromptEngineError } from "../src/index.js";

const payload = {
  target: "video", shot_id: "shot-17",
  initial_state: { assets: [
    { asset_id: "hero", version: 2, asset_type: "character", facts: { appearance: "red coat" } },
    { asset_id: "room", version: 1, asset_type: "location", facts: { layout: "door left" } }
  ] },
  performance: { action: "turns toward the door" },
  camera: { motion: "slow push-in", lens: "50mm" },
  timing: { duration_seconds: 5, fps: 24, beats: [{ start_seconds: 0, end_seconds: 5, action: "turn" }] },
  audio_sync: { dialogue_cues: [{ start_seconds: 1, text: "Who is there?" }] },
  references: [{ asset_id: "room", asset_version: 1, uri: "https://example.test/room.png" }]
};

test("registered model profiles have explicit, versioned prompt dialects", () => {
  assert.ok(MODEL_PROFILES["ltx-2.5"]);
  assert.ok(MODEL_PROFILES["minimax-h3"]);
});

test("adapter preserves shot identity, timing, audio and references", () => {
  const result = adaptVideoPrompt({ payload, model: "ltx-2.5" });
  assert.equal(result.shot_id, "shot-17");
  assert.equal(result.timing.beats.length, 1);
  assert.equal(result.audio_sync.dialogue_cues[0].start_seconds, 1);
  assert.equal(result.references[0].asset_version, 1);
  assert.equal(result.transport.ready, false);
});

test("narrative profile produces a different prompt dialect without changing source payload", () => {
  const before = structuredClone(payload);
  const result = adaptVideoPrompt({ payload, model: "minimax-h3" });
  assert.equal(typeof result.prompt, "string");
  assert.match(result.prompt, /camera:/);
  assert.deepEqual(payload, before);
});

test("unknown model profile fails explicitly", () => {
  assert.throws(() => adaptVideoPrompt({ payload, model: "made-up-model" }), e =>
    e instanceof PromptEngineError && e.code === "UNKNOWN_MODEL_PROFILE");
});

test("unsupported features are surfaced for review rather than silently discarded", () => {
  const result = adaptVideoPrompt({
    payload, model: "generic-video",
    overrides: { capabilities: { timed_beats: false, audio_sync: false, reference_assets: false } }
  });
  assert.equal(result.validation.status, "review_required");
  assert.deepEqual(result.validation.review_items.map(x => x.feature), ["timed_beats", "audio_sync", "reference_assets"]);
  assert.equal(result.references.length, 0);
  assert.equal(result.audio_sync, null);
});
