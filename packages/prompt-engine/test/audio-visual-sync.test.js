import test from "node:test";
import assert from "node:assert/strict";
import { normalizeAudioTimeline } from "../src/index.js";

test("audio timeline normalizes tracks and detects dialogue without lip sync", () => {
  const result = normalizeAudioTimeline({
    durationSeconds: 5,
    dialogue: [{ start_seconds: 1, end_seconds: 2, text: "Hello" }],
    lipSync: [{ start_seconds: 1.1, end_seconds: 1.9, phonemes: ["h", "e", "l", "o"] }],
    soundEffects: [{ start_seconds: 0, end_seconds: 1, sound: "door" }]
  });
  assert.equal(result.tracks.dialogue[0].cue_id, "dialogue:1");
  assert.equal(result.validation.status, "passed");
  const missing = normalizeAudioTimeline({ durationSeconds: 5, dialogue: [{ start_seconds: 1, end_seconds: 2, text: "Hi" }] });
  assert.equal(missing.validation.findings[0].rule_id, "AV-001");
});

test("audio cues outside shot duration are rejected", () => {
  assert.throws(() => normalizeAudioTimeline({ durationSeconds: 2, music: [{ start_seconds: 1, end_seconds: 3 }] }), e => e.code === "INVALID_AUDIO_TIMELINE");
});
