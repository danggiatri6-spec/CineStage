import { PromptEngineError } from "./errors.js";

const seconds = (value, path) => {
  if (!Number.isFinite(value) || value < 0) throw new PromptEngineError("INVALID_AUDIO_TIMELINE", `${path} must be a finite non-negative number.`, { value });
  return value;
};

/** Validate and normalize authored dialogue, phoneme/lip cues, SFX and music cues. */
export function normalizeAudioTimeline({ durationSeconds, dialogue = [], lipSync = [], soundEffects = [], music = [] }) {
  if (!Number.isFinite(durationSeconds) || durationSeconds <= 0) {
    throw new PromptEngineError("INVALID_AUDIO_TIMELINE", "durationSeconds must be greater than zero.");
  }
  const normalize = (items, kind) => items.map((item, index) => {
    const start = seconds(item.start_seconds, `${kind}[${index}].start_seconds`);
    const end = seconds(item.end_seconds, `${kind}[${index}].end_seconds`);
    if (end <= start || end > durationSeconds) {
      throw new PromptEngineError("INVALID_AUDIO_TIMELINE", `${kind} cue must have positive duration and fit inside the shot.`, { kind, index, start, end, durationSeconds });
    }
    return { ...structuredClone(item), cue_id: item.cue_id ?? `${kind}:${index + 1}`, kind, start_seconds: start, end_seconds: end };
  }).sort((a, b) => a.start_seconds - b.start_seconds || a.end_seconds - b.end_seconds);
  const tracks = {
    dialogue: normalize(dialogue, "dialogue"),
    lip_sync: normalize(lipSync, "lip_sync"),
    sound_effects: normalize(soundEffects, "sound_effect"),
    music: normalize(music, "music")
  };
  const findings = [];
  for (const cue of tracks.dialogue) {
    const matching = tracks.lip_sync.some(lip => lip.start_seconds <= cue.end_seconds && lip.end_seconds >= cue.start_seconds);
    if (!matching) findings.push({
      rule_id: "AV-001", severity: "review", cue_id: cue.cue_id,
      message: "Dialogue cue has no overlapping lip-sync cue."
    });
  }
  return {
    timeline_type: "cinestage.audio-visual-timeline",
    timeline_version: "1.0.0",
    duration_seconds: durationSeconds,
    timebase: "seconds",
    tracks,
    validation: { status: findings.length ? "review_required" : "passed", findings }
  };
}
