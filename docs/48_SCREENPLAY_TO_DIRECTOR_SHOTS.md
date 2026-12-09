# Structured Screenplay to Director Shots

CineStage now has a deterministic screenplay planning boundary:

`POST /api/v1/director/plan-screenplay`

## Request

```json
{
  "screenplay": {
    "screenplay_id": "pilot",
    "scenes": [{
      "scene_id": "kitchen",
      "summary": "A tense exchange in the kitchen",
      "set_id": "kitchen_set",
      "characters": ["alice", "bob"],
      "beats": [
        {"type": "dialogue", "speaker": "alice", "text": "Where were you last night?"},
        {"type": "dialogue", "speaker": "bob", "text": "I was at home.", "duration_seconds": 2.0},
        {"type": "action", "actor_id": "alice", "text": "Alice places the key on the table.", "duration_seconds": 1.5}
      ]
    }]
  },
  "fps": 24,
  "words_per_second": 2.7,
  "pause_seconds": 0.45
}
```

## Output and next step

The response contains one DirectorPlan-compatible shot per supplied beat. Each plan
includes stable IDs, duration and FPS, participants, provisional blocking,
performance intent, camera coverage intent, dramatic beat metadata and unresolved
hard constraints for asset resolution.

The base screenplay endpoint still emits one importable plan per beat. The
scene-level coverage endpoint below expands the review choices into concrete
frame-timed cuts. The CelStudio bridge maps shot size and subject priority into
the native Stage camera center and zoom keys. A returned plan can be passed to
the Episode import endpoint after the user supplies explicit actor-to-character
mappings, a set mapping, and a calibrated projection.

The default blocking is a transparent provisional two-dimensional staging layout.
It is not inferred physical choreography and does not claim to solve hand contact,
prop interaction, complex paths, or camera moves. Every plan remains
`review_required`; asset constraints remain unresolved. The import boundary
continues to reject unsupported or unresolved semantics rather than silently
inventing animation.

## Natural language and AI boundary

This endpoint does not parse arbitrary screenplay prose. It accepts structured
scenes, characters, dialogue and action beats. An optional language model may
convert prose into this input contract, but the planner, shot IDs, timing rules,
DirectorPlan output, CelStudio bridge, validation and native rendering do not
require an AI provider.

Dialogue text is preserved as beat metadata; this increment does not yet create
native speech audio, phoneme/viseme curves, or final synchronized dialogue tracks.
Those are subsequent audio-performance integration work.


## Scene-level coverage sequence

A second endpoint now turns the per-beat coverage options into an ordered,
frame-accurate sequence:

POST /api/v1/director/plan-screenplay-coverage

The request accepts the same screenplay and timing fields, plus optional
coverage_selection. This maps a source beat shot_id to an ordered list of
coverage roles. Without an explicit selection, dialogue with multiple actors
expands to speaker close-up, listener reaction, and two-shot; action uses an
action master. A one-person beat does not receive a meaningless two-shot.

The planner allocates integer frames to each cut. Shot durations exactly cover
the source beat's frame count with no overlaps or gaps. Very short beats that
cannot fit the selected cuts are rejected rather than silently dropping shots.
Each sequence item contains a concrete DirectorPlan with a stable shot ID,
allocated duration, camera shot size, coverage role, and subject priority.

The CelStudio bridge converts CU, MCU, MS, and WS into native camera center and
zoom keyframes using the declared character blocking and calibrated projection.
The existing 2D/2.5D Stage camera is used; no 3D camera or new rig is introduced.

The sequence import endpoint is
POST /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/director-sequence-import.
It requires explicit approval of every shot ID, compiles the entire sequence,
runs native CelStudio validation once, and performs one revision-safe save.
A failure in any shot rejects the whole sequence without a partial Episode write.

Dialogue audio is declared as one continuous source across its visual cuts.
The coverage pass does not duplicate speech, synthesize audio, or infer
phoneme alignment. The canonical native audio timeline remains independent.
