import { finding } from "./errors.js";

const normalize = value => String(value ?? "").trim().toLowerCase();
const OPPOSITES = [
  [["face camera", "facing camera", "toward camera"], ["back to camera", "facing away", "away from camera"]],
  [["look left", "gaze left"], ["look right", "gaze right"]]
];

function directionConflict(a, b) {
  const x = normalize(a), y = normalize(b);
  return OPPOSITES.some(([left, right]) =>
    (left.some(v => x.includes(v)) && right.some(v => y.includes(v))) ||
    (right.some(v => x.includes(v)) && left.some(v => y.includes(v)))
  );
}

/**
 * Only detects explicit, same-beat contradictions. Natural-language inference is
 * intentionally conservative; uncertain cases should be reviewed by a director.
 */
export function detectDirectionConflicts(shot) {
  const findings = [];
  const beats = shot.shot_direction.timed_beats ?? [];
  for (let i = 0; i < beats.length; i++) {
    const a = beats[i];
    if (!(a.end_seconds > a.start_seconds)) {
      findings.push(finding("TIME-001", "blocking", `shot_direction.timed_beats[${i}]`, "Beat end_seconds must be greater than start_seconds.", [a]));
    }
    for (let j = i + 1; j < beats.length; j++) {
      const b = beats[j];
      const overlap = Math.max(a.start_seconds, b.start_seconds) < Math.min(a.end_seconds, b.end_seconds);
      if (overlap && directionConflict(a.action, b.action)) {
        findings.push(finding("CONFLICT-001", "blocking", `shot_direction.timed_beats[${i}]`, "Mutually exclusive facing/gaze directions overlap in time.", [a, b], "Separate the directions into non-overlapping timed beats or request director review."));
      }
    }
  }
  const topLevel = shot.shot_direction;
  if (directionConflict(topLevel.character_action, topLevel.gaze_direction)) {
    findings.push(finding("CONFLICT-002", "review", "shot_direction", "Action and gaze text may encode contradictory orientation; automatic interpretation is intentionally avoided.", [topLevel.character_action, topLevel.gaze_direction], "Clarify the intended body orientation and gaze separately."));
  }
  return findings;
}
