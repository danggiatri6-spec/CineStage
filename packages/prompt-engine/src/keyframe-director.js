import { PromptEngineError } from "./errors.js";

function finiteTime(value, label) {
  if (!Number.isFinite(value) || value < 0) {
    throw new PromptEngineError("INVALID_KEYFRAME_TIMELINE", `${label} must be a finite non-negative number.`, { value });
  }
  return value;
}

/**
 * Build a deterministic keyframe plan from authored shot direction.
 * The director does not invent intermediate poses: it emits explicit authored
 * beat boundaries and marks missing visual states for human/model completion.
 */
export function planKeyframes({ shot, maxKeyframes = 8, includeShotEndpoints = true }) {
  if (!shot?.shot_id || !shot?.shot_direction) {
    throw new PromptEngineError("INVALID_SHOT", "Keyframe Director requires shot_id and shot_direction.");
  }
  if (!Number.isInteger(maxKeyframes) || maxKeyframes < 2) {
    throw new PromptEngineError("INVALID_KEYFRAME_LIMIT", "maxKeyframes must be an integer of at least 2.");
  }
  const duration = finiteTime(shot.shot_direction.duration_seconds, "duration_seconds");
  if (duration <= 0) throw new PromptEngineError("INVALID_KEYFRAME_TIMELINE", "duration_seconds must be greater than zero.");
  const beats = [...(shot.shot_direction.timed_beats ?? [])].map((beat, index) => {
    const start = finiteTime(beat.start_seconds, `beats[${index}].start_seconds`);
    const end = finiteTime(beat.end_seconds, `beats[${index}].end_seconds`);
    if (end <= start || end > duration) {
      throw new PromptEngineError("INVALID_KEYFRAME_TIMELINE", "Beat range must be increasing and within shot duration.", { index, start, end, duration });
    }
    return { ...beat, start_seconds: start, end_seconds: end, source_index: index };
  }).sort((a, b) => a.start_seconds - b.start_seconds || a.end_seconds - b.end_seconds);
  for (let i = 1; i < beats.length; i++) {
    if (beats[i].start_seconds < beats[i - 1].end_seconds) {
      throw new PromptEngineError("OVERLAPPING_KEYFRAME_BEATS", "Overlapping authored beats require resolution before keyframe planning.", { first: beats[i - 1].source_index, second: beats[i].source_index });
    }
  }
  const candidates = [];
  if (includeShotEndpoints) {
    candidates.push({ time_seconds: 0, role: "shot_start", action: "Authored shot starting state", source: "shot" });
  }
  for (const beat of beats) {
    candidates.push({
      time_seconds: beat.start_seconds,
      role: "beat_start",
      action: beat.action ?? beat.description ?? null,
      visual_state: beat.visual_state ?? null,
      source: "authored_timed_beat",
      source_index: beat.source_index
    });
    candidates.push({
      time_seconds: beat.end_seconds,
      role: "beat_end",
      action: beat.end_action ?? null,
      visual_state: beat.end_visual_state ?? null,
      source: "authored_timed_beat",
      source_index: beat.source_index
    });
  }
  if (includeShotEndpoints) candidates.push({ time_seconds: duration, role: "shot_end", action: "Authored shot ending state", source: "shot" });
  const unique = [...new Map(candidates.map(item => [`${item.time_seconds}:${item.role === "beat_start" || item.role === "beat_end" ? item.source_index + ":" + item.role : item.role}`, item])).values()];
  const selected = unique.length <= maxKeyframes
    ? unique
    : unique.filter(item => item.role === "shot_start" || item.role === "shot_end").concat(
        unique.filter(item => item.source === "authored_timed_beat").slice(0, Math.max(0, maxKeyframes - (includeShotEndpoints ? 2 : 0)))
      ).sort((a, b) => a.time_seconds - b.time_seconds).slice(0, maxKeyframes);
  const keyframes = selected.map((item, index) => ({
    keyframe_id: `${shot.shot_id}:kf:${String(index + 1).padStart(2, "0")}`,
    ...item,
    needs_visual_state: !item.visual_state && !shot.shot_direction.keyframe_visual_states?.[String(item.time_seconds)],
    visual_state: item.visual_state ?? shot.shot_direction.keyframe_visual_states?.[String(item.time_seconds)] ?? null
  }));
  return {
    plan_type: "cinestage.keyframe-plan",
    plan_version: "1.0.0",
    shot_id: shot.shot_id,
    duration_seconds: duration,
    fps: shot.shot_direction.fps ?? null,
    keyframe_count: keyframes.length,
    keyframes,
    validation: {
      status: keyframes.some(frame => frame.needs_visual_state) ? "review_required" : "passed",
      findings: keyframes.filter(frame => frame.needs_visual_state).map(frame => ({
        rule_id: "KF-001",
        severity: "review",
        keyframe_id: frame.keyframe_id,
        time_seconds: frame.time_seconds,
        message: "No authored visual state exists for this keyframe; do not invent continuity-critical details silently."
      }))
    }
  };
}
