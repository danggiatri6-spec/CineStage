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

The current camera fields are intent metadata, not a finished coverage edit: the
planner does not yet synthesize an establishing master, alternating over-the-shoulder
shots, listener reaction inserts, or a continuity-checked edit sequence. Those require
a separate scene-level coverage pass and reviewable shot-to-shot transition rules.
Do not interpret a `coverage_role` label as proof that CelStudio has rendered that
framing; native camera projection and composition must be verified by the bridge. A returned plan can be passed to the
existing Episode Director import endpoint after the user supplies explicit
actor-to-CelStudio-character mappings, a set mapping, and a calibrated projection.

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


## Coverage proposal increment

Each beat now carries a separate `coverage_options` proposal. Dialogue proposes a speaker close-up, optional listener reaction, and two-shot; action proposes an action master. These are review choices with subject priority and rationale, not additional rendered shots or a committed edit order. The primary DirectorPlan remains one importable shot per beat until a director selects and times a coverage sequence.
