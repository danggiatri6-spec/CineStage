# 01 · Product Specification

## Personas
- **Director:** defines story, performance, staging, shot intent and approvals.
- **Producer:** manages budget, providers, schedules and delivery.
- **Artist/editor:** curates assets, keyframes, takes, sound and cuts.
- **Technical operator:** configures local/cloud inference and diagnoses jobs.

## Project hierarchy
Project → sequences → scenes → shots → takes/generations. Shared project assets include characters, locations, props, wardrobe, reference images, sound assets and style guides. A shot may contain multiple independent keyframes, video takes and editorial versions.

## Primary modules
| Module | Responsibilities |
|---|---|
| Project & Script | screenplay, beats, scene breakdown, revisions |
| Director | character objectives, blocking, shot plan, camera, timing |
| Asset Bible | identity, appearance, wardrobe, locations, props, versions |
| Keyframe Studio | prompt/context assembly, generation, editing, approval, locking |
| Video Studio | text/image/keyframe-to-video, duration, aspect ratio, takes |
| Animation Stage | optional 2D/rigged blocking, camera and timing guide |
| Performance | guide-to-live-action performance, acting references |
| Continuity | identity, wardrobe, geography, prop and temporal checks |
| Editorial | selects, timeline, transitions, sound, subtitles, export |
| Provider Manager | capabilities, credentials, cost estimates, routing and consent |
| Job Center | queue, progress, retry, cancellation, logs and artifacts |

## Required production modes
### Keyframe-first
Script → breakdown → asset lock → director shot plan → generate keyframes → review/lock → generate video → continuity review → edit.

### Video-first
Script → breakdown → asset lock → shot direction → generate complete video directly → review/continuity → edit. Keyframes and animation are optional.

### Director hybrid
Plan staging and camera → generate keyframes → optionally create motion/blocking guide → generate AI live-action shot → review and edit.

Switching mode must not duplicate project assets or lose shot metadata.

## Shot direction schema (conceptual)
A shot direction must be able to represent:
- shot id, scene id, duration and frame rate;
- characters, stable asset/version references and wardrobe;
- per-character world/screen position and body orientation;
- head orientation and gaze target;
- hand targets, held props, contact pairs and interaction state;
- action beats with normalized or frame-based time intervals;
- camera position, lens/framing intent, movement and focus target;
- environment, lighting, mood, dialogue, sound and negative constraints.

## UX requirements
- Always show which asset versions and references are being used.
- Separate editable direction from generated prompt text.
- Make generation cost/credit estimates visible before paid jobs.
- Show take comparison and approval status at shot level.
- Distinguish draft, approved, locked and superseded assets.
- Support undo/version history for creative edits.

## Non-functional requirements
Responsive desktop-first UI; Windows packaging priority; resumable jobs; crash-safe persistence; local-first project storage; accessible keyboard workflows; clear error messages; no silent data loss.
