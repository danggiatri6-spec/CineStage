import { PromptEngineError } from "./errors.js";

const clone = value => structuredClone(value);
const REQUIRED = ["shot_size", "camera_angle", "lens_mm", "camera_movement", "composition", "lighting", "performance", "environment_motion"];

/**
 * Expands a director-approved shot brief into explicit production instructions.
 * It does not silently invent omitted creative decisions: missing fields are
 * surfaced as review items and may be supplied through a style/shot preset.
 */
export function enhanceCinematicShot({ shot, preset = {}, target = "video" }) {
  if (!shot?.shot_id || !shot?.shot_direction) throw new PromptEngineError("INVALID_SHOT_BRIEF", "shot_id and shot_direction are required.");
  if (!["image", "video", "native_animation"].includes(target)) throw new PromptEngineError("UNKNOWN_TARGET", `Unsupported target: ${target}`);
  const direction = clone(shot.shot_direction);
  const enhanced = {};
  const review = [];
  for (const field of REQUIRED) {
    const value = direction[field] ?? preset[field];
    if (value === undefined || value === null || value === "") review.push({ field, reason: "missing_directorial_decision" });
    else enhanced[field] = clone(value);
  }
  const duration = shot.timing?.duration_seconds;
  if (target !== "image" && !(Number.isFinite(duration) && duration > 0)) {
    review.push({ field: "timing.duration_seconds", reason: "positive_duration_required" });
  }
  const beats = direction.timed_beats ?? [];
  let previousEnd = 0;
  for (const [index, beat] of beats.entries()) {
    if (!Number.isFinite(beat.start_seconds) || !Number.isFinite(beat.end_seconds) ||
        beat.start_seconds < 0 || beat.end_seconds <= beat.start_seconds ||
        beat.start_seconds < previousEnd) {
      review.push({ field: `timed_beats[${index}]`, reason: "invalid_or_overlapping_timing" });
    }
    previousEnd = Math.max(previousEnd, beat.end_seconds ?? previousEnd);
  }
  const sections = [
    { heading: "SUBJECT AND PERFORMANCE", content: enhanced.performance ?? direction.character_action ?? null },
    { heading: "SHOT SIZE / ANGLE / LENS", content: { shot_size: enhanced.shot_size, camera_angle: enhanced.camera_angle, lens_mm: enhanced.lens_mm } },
    { heading: "CAMERA MOVEMENT", content: enhanced.camera_movement },
    { heading: "COMPOSITION", content: enhanced.composition },
    { heading: "LIGHTING", content: enhanced.lighting },
    { heading: "ENVIRONMENT MOTION", content: enhanced.environment_motion },
    { heading: "TIMED ACTION", content: beats }
  ];
  return Object.freeze({
    shot_id: shot.shot_id, target, enhanced_direction: enhanced, sections,
    prompt: sections.map(s => `${s.heading}\n${JSON.stringify(s.content)}`).join("\n\n"),
    validation: { status: review.length ? "review_required" : "passed", review_items: review }
  });
}
