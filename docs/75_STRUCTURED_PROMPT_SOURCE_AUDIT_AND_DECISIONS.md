# Structured Prompt Source Code Audit and CineStage Integration Decisions

Date: 2026-12-10

## 1. Audit scope and evidence

This audit compares the current CineStage implementation with repository documentation from:
- [Slate](https://github.com/wassermanproductions/slate) (Apache-2.0; macOS application)
- [Shotkit](https://github.com/whystrohm/shotkit) (Apache-2.0)
- [ComfyUI-H3-VisionPromptor](https://github.com/benjiyaya/ComfyUI-H3-VisionPromptor) (MIT)
- [ComfyUI-MultiModal-Prompt-Nodes](https://github.com/kantan-kanto/ComfyUI-MultiModal-Prompt-Nodes) (GPL-3.0)
- [StoryMind](https://github.com/LinHao-city/StoryMind) (AGPL-3.0)
- [video-director](https://github.com/uniqaiapp/video-director) (MIT, as declared by repository)

Claims below are limited to inspected source documentation and CineStage source files; advertised capabilities have not all been independently executed or benchmarked.

## 2. Existing CineStage code audit

### structured_prompt_compiler.py

Current StructuredShotIntent already includes task/input mode, shot duration, source shot/reference IDs, scene context, subjects, time-coded ActionBeat entries, environment motion, camera framing/movement/speed/focus/axis, lighting/style, dialogue/sound, locked visual facts, creator constraints, unresolved questions and forbidden changes. The compiler deterministically converts this structure to PromptContext and then uses PromptRecipeRegistry. For I2V it avoids restating static scene/subject details and treats the supplied image as visual truth.

Gaps:
- provenance is mostly shot-level, not field-level;
- no explicit confidence/evidence pointer for each inferred detail;
- no field-level distinction between observation, creator instruction, screenplay fact, project-bible fact and model inference;
- performance remains largely free text rather than typed gaze, expression, gesture, posture and micro-action events;
- no typed asset roles for first/last frame, identity, location, prop, motion and audio references;
- provider capability manifests are not represented in this module.

### reference_prompt.py

ReferenceObservation is tied to manifest asset ID and SHA256. ReferencePromptBuilder rejects unbound observations, digest mismatches and duplicate observations. It carries visible content, composition, lighting, palette, locked facts and uncertain details into PromptContext.

Gaps:
- no vision provider interface or execution job;
- no structured per-observation subject/entity/attribute representation;
- no confidence or region/time evidence;
- uncertain_details are stored but not currently surfaced as explicit review warnings by the builder;
- ShotPromptEnhancement is creator-approved but free text, so automated additions need stronger provenance and lock validation.

## 3. External patterns worth adopting

### Slate: production-aware editing and compilation
Adopt film-bible context inherited by scene/shot; explicit shot controls; line-level picture-lock and mute/export semantics; coverage planning and sequence continuity handoffs; provider-specific preflight warnings and compression. Do not copy its macOS application architecture into the cross-platform CineStage product.

### Shotkit: planning and review loop
Adopt machine-readable storyboard/shot plans; separate prompt-generation and visual-critique responsibilities; immutable run/round directories and input hashes; targeted regeneration of failed shots only; approval before expensive generation.

### H3-VisionPromptor: reference understanding
Its documented flow is: local VLM reference analysis -> task-specific prompt writing -> deterministic post-processing (reference alignment, required-field repair, character-budget trimming and validation warnings). It distinguishes T2V, I2V, first/last-frame, last-frame and multi-reference modes. It supports up to four images in the documented node. This is a valuable separation of stages, but output is MiniMax H3-specific and runtime requires recent ComfyUI V3 text-generation support plus a compatible generative VLM text encoder. Reuse the architecture, not its H3-specific output format as CineStage's canonical schema.

### ComfyUI-MultiModal-Prompt-Nodes: task-specific visual prompting
Its documentation describes separate Qwen Image Edit and Wan T2V/I2V flows, local GGUF or API model paths, multi-image support and target-language correction. Its license is GPL-3.0; treat as behavioral reference unless code reuse is separately approved.

### StoryMind: screenplay-to-shot decomposition
Useful patterns include structured shot scale/movement/lighting, character anchors and cross-shot visual anchors. Its AGPL-3.0 license is a material code-reuse constraint. Treat as research input, not a direct code dependency.

## 4. Recommended canonical data model additions

Do not replace StructuredShotIntent. Add a versioned provenance and performance layer around it.

### Field provenance
Every generated or imported field should carry:
- origin: creator | screenplay | project_bible | reference_observation | continuity_rule | model_inference | imported_template;
- source_id: exact source object/asset/document ID where available;
- evidence: optional region, timestamp, observation ID or quoted source span;
- confidence: optional calibrated value; null when not meaningful;
- lock: locked | editable | review_required;
- created_by: user, named model/provider, or deterministic compiler;
- revision: immutable revision identifier.

Rules: creator-locked values cannot be overwritten by inference; an observation is not automatically a creator-approved lock; low-confidence inferences remain review-required or omitted; conflicting evidence creates a warning; final provider prompt stores IDs of all contributing source fields.

### Performance plan
Introduce typed events for gaze target/offset, facial expression/transition, gesture/hand pose, posture/weight shift, body movement/spatial path, micro-actions (blink, breath, hesitation, reaction), event start/end time and intensity. Map supported events to CelStudio native actions; unsupported events remain explicit warnings.

### Reference roles
Represent each asset role explicitly: first_frame, last_frame, character_identity, character_state, location, prop, costume, composition, motion_reference, audio_reference. One image may have multiple roles, but roles must be creator-supplied or explicitly inferred with provenance.

## 5. Recommended processing pipeline

1. Ingest: validate media, compute content hash, preserve original.
2. Role assignment: creator chooses or AI suggests reference role; suggestions remain reviewable.
3. Vision observation: describe visible evidence separately for each image; do not infer hidden details.
4. Intent synthesis: combine screenplay, director brief, project bible, continuity and observations into typed shot intent.
5. Conflict/gap analysis: identify missing action, timing, performance or camera details; ask only when essential, otherwise keep unknown.
6. Creator lock resolution: protect locked values and expose conflicts.
7. Provider compilation: adapt the same intent to task mode, syntax, constraints and limits.
8. Preflight: verify references, duration, resolution, aspect ratio, unsupported fields, prompt length and required inputs.
9. Generation: create immutable take record and preserve exact prompt/model/parameters.
10. Review: compare output with intent by dimension; revise only failed dimensions.
11. Native animation bridge: compile the same intent into supported CelStudio actions and timeline events.

## 6. MVP implementation order

P0: field-level provenance schema and validators; typed reference roles; pluggable vision-observation interface; prompt preview labeling creator facts/observations/inference/warnings; tests proving creator locks cannot be overwritten.

P1: one local VLM and one cloud vision path behind the same interface; Seedance and Kling capability manifests with source date/version; structured performance events and native animation bridge; take evaluation and targeted repair loop.

P2: Slate-style coverage planning and sequence chunk handoffs; Shotkit-style review board and selective regeneration; provider capability discovery and drift monitoring.

## 7. Acceptance tests

- Same source intent compiles deterministically for the same recipe version.
- Switching provider changes only provider-specific serialization, not creator intent.
- I2V does not redundantly rewrite visual facts already established by keyframe.
- Creator-locked identity, wardrobe, props, composition and blocking survive every compile.
- Every inferred field identifies origin and evidence or is omitted.
- Unknown details remain unknown; no invented camera/lens metadata from pixels.
- Conflicting references generate warnings.
- Unsupported provider features are surfaced in preflight.
- A failed take can be revised without mutating original prompt/take.
- Native animation compilation reports unsupported action/performance semantics.

## 8. Decision

CineStage should use one canonical shot-intent model and multiple deterministic compilers: video-provider compiler(s), CelStudio native-animation compiler, audio/voice compiler and storyboard/production-document exporter. Do not create separate competing prompt databases per model. Store reusable knowledge as structured templates and capability manifests, and compile it only at execution time.


## 9. Scene reference submission and continuity (normative requirement)

A newly discovered screenplay location must enter a `reference_required` state and receive a creator-approved master scene reference before formal video generation. Repeated appearances of the same story location must resolve to the same stable `scene_id`; shots bind to a scene version/state and explicit reference asset IDs, not merely a text name. Reuse the approved master reference plus the best matching approved viewpoint/state reference. Missing viewpoints must trigger a request to derive or submit a view, never a silent fallback to an unrelated scene.

Scene identity anchors (spatial layout, architecture, doors/windows, fixed furniture/props, terrain, materials and style) are preserved by default. Story-driven changes such as day/night, weather, destruction or moved objects are represented as approved scene states/versions under the same scene ID, with screenplay evidence and change records. AI observations are not creator approval; inferred facts remain reviewable and cannot overwrite creator-locked facts. Every take records scene ID, version/state, reference asset IDs and hashes so old outputs remain reproducible.

The complete product flow, data contracts, UI gates, AI pipeline, continuity rules, integration points and acceptance tests are specified in [docs/76_SCENE_REFERENCE_CONTINUITY_REQUIREMENTS.md](76_SCENE_REFERENCE_CONTINUITY_REQUIREMENTS.md). This is a requirement, not a claim that the feature is already implemented.
