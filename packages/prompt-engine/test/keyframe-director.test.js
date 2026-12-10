import test from "node:test";
import assert from "node:assert/strict";
import { planKeyframes, PromptEngineError } from "../src/index.js";

const shot = { shot_id: "s1", shot_direction: {
  duration_seconds: 6, fps: 24,
  timed_beats: [
    { start_seconds: 1, end_seconds: 2, action: "looks up", visual_state: { gaze: "up" } },
    { start_seconds: 3, end_seconds: 5, action: "turns around" }
  ]
}};

test("keyframe plan follows authored beat boundaries and flags missing visual states", () => {
  const plan = planKeyframes({ shot });
  assert.equal(plan.keyframe_count, 6);
  assert.equal(plan.keyframes[1].visual_state.gaze, "up");
  assert.equal(plan.validation.status, "review_required");
  assert.equal(plan.validation.findings.length, 5);
});

test("keyframe plan enforces timeline bounds and non-overlapping beats", () => {
  assert.throws(() => planKeyframes({ shot: { ...shot, shot_direction: { ...shot.shot_direction, timed_beats: [{ start_seconds: 1, end_seconds: 7 }] } } }), e => e.code === "INVALID_KEYFRAME_TIMELINE");
  assert.throws(() => planKeyframes({ shot: { ...shot, shot_direction: { ...shot.shot_direction, timed_beats: [{ start_seconds: 1, end_seconds: 4 }, { start_seconds: 3, end_seconds: 5 }] } } }), e => e.code === "OVERLAPPING_KEYFRAME_BEATS");
});

test("keyframe cap retains shot endpoints", () => {
  const plan = planKeyframes({ shot, maxKeyframes: 3 });
  assert.equal(plan.keyframe_count, 3);
  assert.equal(plan.keyframes[0].role, "shot_start");
  assert.equal(plan.keyframes.at(-1).role, "shot_end");
});

test("invalid keyframe cap fails", () => {
  assert.throws(() => planKeyframes({ shot, maxKeyframes: 1 }), PromptEngineError);
});
