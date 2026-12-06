# 21 · Director Intent Schema v1

> Status: Architecture contract proposal  
> Scope: Shot-level direction, actor performance intent, spatial interaction, camera intent, temporal beats, validation and provider prompt compilation.  
> Compatibility: Extends `03_DIRECTOR_SYSTEM.md`, `04_ANIMATION_STAGE.md`, `12_DATA_MODEL.md`, and `15_TEST_PLAN.md`.  
> This document defines the semantic source of truth. It does not prescribe a particular AI model, 3D engine, animation renderer, or final video-generation provider.

## 1. Design principles

1. **Director intent is the source of truth.** Prompts, stage guides, keyframe plans and provider payloads are derived artifacts.
2. **Separate independent controls.** Root transform, torso orientation, head orientation, eye gaze, left/right hand targets, contacts, prop ownership and camera direction must never be collapsed into one field.
3. **Intent is not execution.** A declared relationship is not automatically solved or validated.
4. **Time is first-class.** Actions, gaze, contacts, dialogue, prop transfers and camera motion have independent intervals and may overlap.
5. **Every target is addressable.** A hand can target a character's hand, a prop anchor, a world point or a named stage anchor.
6. **Coordinate systems are explicit.** Every transform and point declares or inherits a documented coordinate frame and unit convention.
7. **Human decisions are preserved.** AI proposals are suggestions until accepted by the director; approved revisions are immutable snapshots.
8. **Stage is optional.** A shot can be generated from structured intent without creating a 2D/3D stage scene.
9. **Provider-neutral first.** Schema fields describe cinematic intent, not model-specific prompt syntax.
10. **Unknown stays unknown.** Validation must report unresolved constraints instead of silently guessing.

## 2. Conceptual layers

The schema is divided into six layers:

| Layer | Responsibility | Examples |
|---|---|---|
| Scene context | Dramatic meaning and participants | relationship, objective, emotional beat |
| Blocking | Where performers and props are | position, spacing, screen side |
| Performance | What each performer does | body, torso, head, gaze, hands, action |
| Interaction | What connects participants | touch, hold, handoff, support |
| Camera | How the audience sees the action | framing, lens intent, axis, movement |
| Timing | When each event occurs | interval, overlap, transition, hold |

A DirectorIntent revision owns all six layers for one shot. Separate reusable libraries may supply action templates, camera presets and anchor definitions, but the shot snapshot must resolve their exact versions.

## 3. Identity, revision and timebase

### 3.1 Required envelope

- `schema_version`: semantic schema version, initially `1.0`.
- `intent_id`: stable UUID for the logical shot direction.
- `revision_id`: immutable UUID for this revision.
- `parent_revision_id`: prior revision, null for the first.
- `project_id`, `scene_id`, `shot_id`: owning entities.
- `status`: `draft | proposed | review_required | approved | locked | superseded`.
- `created_at`, `created_by`, `approved_at`, `approved_by`.
- `timebase`: frame rate, duration and time unit.
- `coordinate_system`: handedness, up axis, forward axis, unit and origin description.
- `participants`: actor IDs and exact asset-version references.
- `scene_anchors`: named local/world anchor definitions.
- `blocking`, `performances`, `interactions`, `camera`, `beats`.
- `constraints`: declared constraints and their resolution status.
- `validation`: latest validation report, validator version and timestamp.

### 3.2 Timebase rules

Canonical authoring time is seconds from shot start, represented as decimal values. Frame indices are derived using the shot frame rate. API payloads must not mix frame numbers and seconds without an explicit unit.

Intervals use half-open semantics `[start, end)`; start is inclusive, end is exclusive. Zero-duration events are prohibited except explicitly modeled instants such as a transfer-completion marker. Events may overlap unless a constraint says otherwise.

For a six-second shot at 24 fps, the valid frame range is 0–143 and the duration is 6.0 seconds. A nine-keyframe suggestion is a planning default, not a required sample count.

## 4. Coordinate system and transforms

CineStage v1 should use a right-handed world coordinate system:
- +Y is up;
- +Z is the default forward direction;
- +X is world right;
- distance unit is meters;
- rotations are quaternions in serialized data;
- editor display may expose Euler angles, but Euler values are not canonical storage.

Every transform includes:
- `position: {x, y, z}`;
- `rotation: {x, y, z, w}`;
- optional `scale: {x, y, z}`, defaulting to 1.

Named frames:
- `world`: shot world frame;
- `actor_root`: actor origin;
- `actor_local`: actor-local axes;
- `camera`: camera-local axes;
- `screen`: projected screen-space frame;
- `object_local`: prop/environment object-local frame.

A target point must specify `frame` or reference a named anchor. Do not infer whether a coordinate is world-space or actor-local from numeric values.

## 5. Actor blocking

Each participant has a blocking record:

- `actor_id` and `character_version_id`;
- `root_transform`: world position and root orientation;
- `screen_side`: optional `left | center | right | offscreen_left | offscreen_right`;
- `screen_depth`: optional director-readable depth layer;
- `path`: optional root motion segments;
- `spacing_constraints`: desired distance/range to other participants;
- `stage_proxy_ref`: optional stage object reference.

Root orientation describes the actor's overall body heading. It must not be changed as a side effect of hand-target solving, gaze solving or prop interaction.

## 6. Actor performance channels

Every actor performance is independent from blocking and camera.

### 6.1 Body and torso

- `body_facing`: target direction or target entity/anchor for the overall body.
- `torso_orientation`: optional local orientation offset or target.
- `posture`: standing, seated, crouching, leaning, lying, kneeling or a named extensible pose.
- `weight_shift`: optional support foot/side, center-of-mass intent and timing.
- `movement`: one or more action clips with start/end, action ID, intensity, transition and blend parameters.

Body facing and torso orientation may differ within validated anatomical limits.

### 6.2 Head orientation

- `head_target`: entity, anchor or world point.
- `head_orientation_offset`: optional local quaternion.
- `head_motion`: timed turns, nods, tilts and holds.

Head target is not automatically identical to eye gaze. A character may turn their head toward a sound while keeping their eyes on another person.

### 6.3 Eye gaze

- `gaze_target`: entity, anchor or world point.
- `gaze_mode`: `direct | peripheral | averted | downcast | search | closed`.
- `gaze_events[]`: timed target changes, each with transition duration and optional dwell.
- `attention_priority`: optional priority when several targets compete.

Gaze target is semantic attention intent. Do not attempt to model detailed eye micro-saccades as deterministic stage animation; the final performance model may realize natural eye motion.

### 6.4 Left and right hand channels

Left and right hands are separate records. Each may contain:
- `target`: entity, named anchor or point;
- `target_frame`;
- `palm_orientation`;
- `gesture`: point, open_palm, grasp, release, wave, touch, support, hold or custom;
- `grip`: open, relaxed, contact, holding, closed;
- `finger_detail`: optional high-level intent only;
- `events[]`: timed reach, contact, hold and release phases.

A hand target never changes root/body facing. If the actor must turn to reach a target, that turn must be an explicit body/root action authored or accepted by the director.

### 6.5 Emotion and performance

- `emotional_state`: extensible controlled vocabulary;
- `intensity`: normalized 0–1;
- `performance_notes`: concise natural-language direction;
- `reaction_delay`: optional seconds;
- `tempo`: slow, measured, natural, brisk or custom;
- `subtext`: optional dramatic intent, not a visual guarantee.

Emotion labels are performance guidance, not proof that a generated take visually communicates the emotion. Vision review must assess the rendered result separately.

## 7. Interaction graph

Interactions are explicit graph edges between actors, props and anchors. Each edge includes:
- `interaction_id`;
- `type`: `look_at | gesture_toward | reach_toward | touch | hold | support | embrace | handoff | push | pull | block | follow | lead | custom`;
- `source` and `target` references;
- optional `body_part` and `target_body_part`;
- `interval`;
- `intent_strength`;
- `required`: whether failure blocks approval;
- `status`: `declared | solved | validated | rejected | unresolved`;
- `solver_output_ref` and `validation_findings[]`.

A graph edge declares intent; it does not itself prove physical contact. For example, `reach_toward` can be solved to a hand target without implying contact. `touch` requires a contact interval and compatible body-part targets. `handoff` requires ownership transfer semantics.

### 7.1 Contact lifecycle

Contact records contain:
- initiator and receiver;
- source and target body/prop anchors;
- contact type: fingertip, palm, hand, forearm, shoulder, torso, embrace or custom;
- start and end;
- approach, contact, sustain and release phases;
- continuity requirement;
- tolerance and confidence.

The contact lifecycle is:
`planned -> approaching -> established -> sustained -> releasing -> released`.
A generated video is not assumed to follow this lifecycle merely because the direction declares it; post-generation review must evaluate visible contact.

### 7.2 Prop ownership and handoff

A prop has one authoritative ownership state at a time:
- `unassigned`;
- `owned_by_actor(actor_id, hand)`;
- `supported_by_actor(actor_id, body_part)`;
- `placed_at(anchor_id)`;
- `in_transit(from_actor, to_actor)`.

A handoff must define:
- source owner and hand;
- receiving actor and hand;
- prop ID/version;
- transfer start and completion time;
- whether two-person contact is required during transfer;
- resulting ownership state.

The ownership state changes at the transfer-completion instant, not at the beginning of reach. Validation must reject contradictory simultaneous owners unless the interaction explicitly allows shared support.

## 8. Camera intent

Camera is a separate track, not a property of any actor.

Required/optional fields:
- `camera_id`;
- `shot_size`: ECU, CU, MCU, MS, MWS, WS, EWS or custom;
- `angle`: eye_level, high, low, overhead, dutch or custom;
- `lens_intent`: focal length or qualitative look;
- `camera_transform`;
- `movement`: static, pan, tilt, dolly, truck, pedestal, handheld, crane, orbit or custom;
- `focus_target`;
- `depth_of_field_intent`;
- `composition`: subject priority, headroom, lead room, negative space and screen position;
- `screen_direction`: actor screen-side constraints and movement vector;
- `axis_id` and `axis_side`;
- `coverage_role`: master, two_shot, over_shoulder, single, insert, reaction or custom.

### 8.1 Axis and screen direction

The schema must distinguish:
- world left/right;
- actor-relative left/right;
- camera-relative left/right;
- screen left/right.

These are not interchangeable. Screen direction is evaluated after camera projection.

An axis crossing warning is raised when a camera move or cut changes the relative screen sides of interacting actors without an explicit motivated crossing, neutral shot or director override. The validator should report the issue; it must not silently rotate actors or camera to hide it.

## 9. Beats and temporal events

A beat is a dramatic unit with:
- `beat_id`;
- `start`, `end`;
- `dramatic_function`;
- `initiator`;
- `action`;
- `reaction`;
- `dialogue_ref` or text;
- `emotional_turn`;
- `attention_target`;
- `required_visual_outcome`;
- optional `pause` and `overlap_policy`.

Beat-level direction may generate subordinate events for movement, gaze, hand gesture, contact, prop transfer and camera movement. Subordinate events retain traceability to the parent beat.

The schema must allow asynchronous reactions: Actor B may react after Actor A's action begins, rather than forcing all participants into synchronized action starts.

## 10. Constraint lifecycle and validation

Every constraint has:
- `constraint_id`;
- `kind`;
- `participants`;
- `parameters`;
- `priority`: hard, soft or advisory;
- `source`: director, imported_script, AI_proposal or system_rule;
- `status`: declared, solved, validated, rejected or unresolved;
- `solver_version`;
- `evidence`;
- `override`, including director identity and reason when applicable.

### 10.1 Status semantics

- **declared**: the intent exists; no claim of feasibility.
- **solved**: a solver produced concrete transforms/targets.
- **validated**: a validator checked the result against the declared tolerance.
- **rejected**: the solver/validator found a conflict or impossible requirement.
- **unresolved**: not evaluated, unsupported or missing required information.

Never set validated merely because referenced entities exist.

### 10.2 Validation classes

1. Schema validation: required fields, IDs, types, ranges and time intervals.
2. Reference validation: actor/prop/asset versions and anchors exist.
3. Geometric validation: distance, reachability, collision, contact and visibility.
4. Temporal validation: action ordering, ownership changes and contact intervals.
5. Camera validation: framing, occlusion, axis and screen direction.
6. Continuity validation: actor identity, wardrobe, prop state, position and direction across shots.
7. Provider compatibility: requested duration, references, camera motion and unsupported controls.
8. Human review: creative intent, emotional meaning and acceptable ambiguity.

Hard constraint failure blocks approval unless a director explicitly overrides with a reason. Soft constraints produce warnings and weighted scores. Advisory constraints inform the director but do not block.

## 11. Solver boundaries

The deterministic stage solver may calculate:
- root blocking and paths;
- body/torso/head target orientation;
- hand target positions;
- approximate reachability;
- contact anchor alignment;
- prop ownership timeline;
- camera framing and projected screen positions;
- collision/occlusion warnings.

The stage solver must not claim to generate final human performance. Facial micro-expression, natural eye behavior, finger articulation, skin deformation, cloth dynamics and nuanced acting are delegated to AI video generation and evaluated afterward.

A 2D stage may solve projected composition and blocking. A 3D stage may solve richer spatial constraints. Both must emit the same DirectorIntent contract. The schema must not require a 3D scene.

## 12. Provider prompt compilation

Prompt compilation is a one-way transformation:

`DirectorIntent + AssetSnapshot + ProviderCapabilities -> PromptPackage`

PromptPackage contains:
- readable scene summary;
- actor identity and appearance constraints;
- blocking and interaction summary;
- performance intent;
- camera intent;
- temporal/action description;
- positive and negative constraints;
- exact reference asset IDs and hashes;
- provider-specific mapping and unsupported-field warnings;
- compiler version and source intent revision hash.

The compiler must:
- preserve actor names/IDs consistently;
- express relationship and hand targets explicitly;
- avoid contradictory natural-language directions;
- omit unsupported provider controls rather than pretending they are applied;
- preserve unresolved warnings;
- never mutate the source DirectorIntent.

Each generation stores the exact PromptPackage and source revision hash used.

## 13. Versioning, approval and edit semantics

- Draft revisions are mutable only through optimistic concurrency.
- Every save creates a revision or an auditable revision event; approved revisions are immutable.
- Approval binds to the exact revision hash and exact asset snapshot.
- Any edit after approval creates a new draft revision and invalidates approval for production of the changed content.
- AI-generated proposals are stored with provenance and cannot silently overwrite director-authored fields.
- Director overrides require identity, timestamp, reason and the constraint overridden.
- Prompt compilation and stage solving are reproducible from the frozen revision, solver/compiler versions and referenced assets where deterministic behavior is expected.

## 14. Illustrative interaction example

Scenario: In a six-second two-shot, the woman remains oriented toward the man, looks at his face, and extends her right hand toward his left hand. The man keeps his torso orientation and raises his left hand to meet hers. Contact is established, then he transfers a small prop to her.

The following is illustrative pseudocode, not a final JSON Schema or API payload:

```json
{
  "schema_version": "1.0",
  "timebase": {"unit": "seconds", "fps": 24, "duration": 6.0},
  "coordinate_system": {
    "handedness": "right",
    "up": "+Y",
    "forward": "+Z",
    "unit": "meters"
  },
  "performances": [
    {
      "actor_id": "woman",
      "body_facing": {"target": {"entity_id": "man"}},
      "gaze_target": {"entity_id": "man", "anchor": "face"},
      "right_hand": {
        "target": {"entity_id": "man", "anchor": "left_hand"},
        "gesture": "reach",
        "events": [{"type": "reach", "start": 1.2, "end": 2.4}]
      }
    },
    {
      "actor_id": "man",
      "body_facing": {"target": {"entity_id": "woman"}},
      "torso_orientation": {"mode": "maintain"},
      "gaze_target": {"entity_id": "woman", "anchor": "face"},
      "left_hand": {
        "target": {"entity_id": "woman", "anchor": "right_hand"},
        "gesture": "open_palm",
        "events": [{"type": "reach", "start": 1.8, "end": 2.5}]
      }
    }
  ],
  "interactions": [
    {
      "type": "touch",
      "source": {"actor_id": "woman", "body_part": "right_hand"},
      "target": {"actor_id": "man", "body_part": "left_hand"},
      "interval": {"start": 2.4, "end": 3.2},
      "status": "declared"
    },
    {
      "type": "handoff",
      "source": {"actor_id": "man", "body_part": "left_hand"},
      "target": {"actor_id": "woman", "body_part": "right_hand"},
      "prop_id": "small_prop",
      "interval": {"start": 3.0, "end": 4.0},
      "transfer_complete_at": 3.8,
      "status": "declared"
    }
  ]
}
```

Expected semantic behavior:
- The woman's right-hand target must not rotate her root or body.
- The man's torso must remain stable unless a separate turn is directed.
- The gaze targets remain independent from hand targets.
- Contact is not considered established before the contact interval.
- Prop ownership changes only at 3.8 seconds.
- Camera validation confirms both hands and both faces remain legible in the intended two-shot.
- The generated take must be reviewed for visible hand contact and successful transfer.

## 15. API and event contract implications

Suggested resources:
- `GET/POST /shots/{shot_id}/director-intents`
- `GET/PATCH /director-intents/{intent_id}/draft`
- `POST /director-intents/{intent_id}/validate`
- `POST /director-intents/{intent_id}/solve`
- `POST /director-intents/{intent_id}/approve`
- `POST /director-intents/{intent_id}/compile-prompt`
- `GET /director-intents/{intent_id}/revisions`

Suggested events:
- `director_intent.created`
- `director_intent.revised`
- `director_intent.validation_completed`
- `director_intent.solve_completed`
- `director_intent.approved`
- `director_intent.superseded`

Every solve/compile operation records the source revision hash. Long-running solve operations must not update a newer revision accidentally.

## 16. Acceptance tests

1. **Independent hand target:** changing a hand target does not change root/body orientation.
2. **Independent gaze:** changing gaze target does not change head or body unless a separate coupling policy is explicitly selected.
3. **Head/body divergence:** head may turn toward one target while eyes remain on another.
4. **Two-person response:** Actor A reaches toward Actor B while B maintains body orientation and raises a hand in response.
5. **Contact lifecycle:** contact cannot be validated before its declared start; release ends contact.
6. **Handoff ownership:** prop has one owner before transfer and one owner after transfer; ownership changes only at completion.
7. **Coordinate-frame safety:** actor-local target and world target with same numeric values are interpreted differently.
8. **Rotated anchors:** object-local anchors rotate with their parent object.
9. **Screen direction:** screen left/right is evaluated in camera projection, not inferred from world X.
10. **Axis crossing:** unmotivated axis crossing produces a warning or hard failure according to project policy.
11. **Constraint truthfulness:** unresolved or merely solved constraints cannot be reported as validated.
12. **Temporal overlap:** gaze, movement, dialogue, contact and camera events can overlap without data loss.
13. **Revision immutability:** approving a revision prevents in-place mutation; edits create a new revision.
14. **Approval invalidation:** changing intent or asset snapshot invalidates the prior generation approval.
15. **Prompt traceability:** every prompt package points to exact intent and asset snapshot hashes.
16. **Provider capability:** unsupported controls generate explicit warnings and are not falsely marked as applied.
17. **No-stage workflow:** a shot without an Animation Stage scene can still validate schema, compile a prompt and generate video.
18. **2D/3D parity:** both stage implementations serialize to the same DirectorIntent contract.

## 17. Implementation sequence

### Phase A — Domain schema
- Pydantic models and JSON Schema generation;
- UUID/revision/hash envelope;
- coordinate/timebase types;
- strict reference validation.

### Phase B — Interaction semantics
- independent body/head/gaze/hand channels;
- contact lifecycle;
- prop ownership and handoff state machine;
- constraint status semantics.

### Phase C — Director and stage integration
- editor forms and timeline tracks;
- 2D stage adapters;
- optional 3D solver adapter;
- solve/validate reports and visual overlays.

### Phase D — Generation integration
- immutable AssetSnapshot binding;
- provider capability negotiation;
- prompt compiler;
- generation provenance and post-generation vision review.

Do not start with IK or detailed rigging. First ensure the schema correctly expresses intent and passes the acceptance tests. A sophisticated solver cannot repair an ambiguous or incorrectly modeled director instruction.

## 18. Open decisions before implementation

1. Whether screen-space coordinates use normalized 0–1, pixels, or both at the UI boundary (canonical schema should remain frame-explicit).
2. The controlled vocabulary and localization strategy for action/emotion labels.
3. Whether root transforms are authored as absolute samples, path segments or both.
4. Whether contact tolerances are expressed in meters, confidence ranges or provider-independent semantic categories.
5. The exact policy for director overrides of hard constraints.
6. Which solver features are available in the first 2D-only release.

These decisions do not block adopting the semantic separation and revision rules defined above.


## 14. Explicit prop state timeline (v1 implementation extension)

The top-level optional `prop_state_events[]` field records authoritative prop
state changes. Each event has `event_id`, `prop_id`, `time`, and `state`,
with state-specific references:

- `unassigned`: no owner;
- `owned_by_actor`: requires `actor_id`, optionally `hand`;
- `supported_by_actor`: requires `actor_id`, optionally `body_part`;
- `placed_at`: requires `anchor_id`;
- `in_transit`: requires `from_actor_id` and `to_actor_id`.

For a handoff, the initial owner must be explicitly declared at t=0. A matching
ownership event must identify the receiving actor and occur exactly at
`transfer_complete_at`, referencing the handoff `interaction_id`. The state
change therefore happens at transfer completion, never at reach initiation.
