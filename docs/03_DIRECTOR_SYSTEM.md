# 03 · Director System

## Purpose
Translate screenplay intent into production-ready, inspectable shot direction. The Director is an assistant to the human director, not an authority that silently changes approved creative decisions.

## Pipeline
1. Parse screenplay into scenes, beats, dialogue and action.
2. Identify characters, objectives, emotional turns and relationships.
3. Propose scene geography and screen direction.
4. Propose shot coverage, framing, lens language and movement.
5. Generate shot-level action timelines and interaction constraints.
6. Validate continuity and unresolved ambiguities.
7. Present a reviewable plan; require director approval before production.

## Character relationship model
Represent relationships as explicit scene context: who addresses whom, emotional intent, power dynamic, distance, attention target and interaction state. Do not infer a relationship solely from proximity.

## Spatial and interaction direction
Per character, store position, body facing, head facing and gaze target separately. Store hand targets independently from body orientation. Model held object, contact target, contact type and contact interval. This prevents common failures such as a character facing the wrong partner or hands gesturing away from the intended person.

## Time model
Use a normalized 0–1 timeline or frame/timecode intervals. Actions may overlap. Dialogue, gesture, gaze shifts, prop transfers and camera movement each have their own intervals. A six-second shot may start with nine keyframe suggestions as a useful default, but density must adapt to motion complexity and model limits; nine is not a hard cap.

## Camera direction
Support shot size, angle, lens/look intent, camera position, movement path, movement speed, focus target, depth cues and screen direction. Keep camera intent distinct from character blocking.

## Output
Produce structured shot direction, readable director notes, reference requirements, generation constraints and validation warnings. Prompt text is a derived representation, never the only stored source of truth.

## Human authority
Director can edit, approve, lock or reject any proposed beat, shot, asset or generation. The system must preserve both original and revised decisions in history.
