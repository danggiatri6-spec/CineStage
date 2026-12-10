# Prompt Engine Foundation (Phase 1)

Status: implementation contract / draft. This document defines the first executable slice; it does not claim that runtime integration is complete.

## Goal

Turn one canonical shot-direction record into three independent generation payloads: image, AI video, and native animation. Keep reusable facts in the Asset Bible and shot-specific intent in the shot record. Never ask a language model to recreate locked character/location facts from memory on every shot.

## Scope of Phase 1

1. Canonical Shot and Asset contracts.
2. Source-preserving research/template records.
3. Asset injection and template composition contracts.
4. Three separate compiler interfaces.
5. Deterministic validation and continuity findings.
6. Golden fixtures and acceptance criteria.

Out of scope: provider API calls, paid generation, UI, timeline renderer, automatic prompt mining, and production model adapters. Those are later phases.

## Pipeline

`Research Import -> Source Record -> Normalize -> Human Review -> Template Registry -> Shot + Asset Resolution -> Asset Injection -> Cinematic Enhancement -> Target Compiler -> Validation -> Generation Job`

Every stage emits a versioned artifact and provenance record. A failed validation blocks compilation unless a rule is explicitly marked advisory.

## Core data ownership

- **Asset Bible** owns immutable, versioned character, location, wardrobe, prop and style facts.
- **Shot** owns sequence, blocking, action, expression, camera, timing, lighting intent and requested output targets.
- **Template Registry** owns reusable cinematography/motion/lighting/audio/editing patterns, including source provenance.
- **Compiler** translates canonical intent; it must not invent missing asset facts.
- **Continuity Auditor** compares shot references and neighboring shots; it reports conflicts instead of silently resolving ambiguous intent.

## Contracts

### Shot

Required identifiers: `shot_id`, `scene_id`, `sequence`. Asset references are IDs, never duplicated descriptive biographies. `shot_direction` is shot-local. `generation_targets` may contain any subset of `image`, `video`, `native_animation`; no target is implicitly mandatory.

### Asset

Each asset has a stable `asset_id`, `asset_type`, immutable `version`, descriptive facts, reference media records and optional continuity locks. A change creates a new version; it never overwrites a version already referenced by a shot.

### Research source and normalized template

Keep two linked records:
- `source_record`: original text/file excerpt, URL, author, license status, source version and import timestamp. Preserve source wording exactly.
- `normalized_template`: CineStage category, structured parameters, compatible targets/models, extracted constraints, confidence and review state.

Every extracted field must carry provenance and confidence. Unknown values remain unknown. Do not infer missing parameters. Templates with unresolved low-confidence fields are review-required and cannot be auto-applied to locked constraints.

## Compiler interfaces

All compilers accept the same resolved shot context but return target-specific payloads.

- `ImageCompiler.compile(context) -> ImagePayload`: static composition, pose, scene, light, lens/framing and image references.
- `VideoCompiler.compile(context) -> VideoPayload`: initial state, subject action over time, camera/environment motion, duration, fps, timing, dialogue/audio constraints and reference frames.
- `NativeAnimationCompiler.compile(context) -> AnimationPayload`: rig/character IDs, pose/keyframe tracks, transform curves, spatial paths, interpolation, duration and audio sync markers. It must preserve the existing native animation system; do not translate this into prose-only video prompting.

No compiler may mutate canonical Shot or Asset data. Compilers are deterministic for identical inputs, template versions and adapter versions.

## Asset injection rules

1. Resolve each referenced asset ID to an explicit version (or a documented pinned-version policy).
2. Inject locked character appearance, wardrobe, location layout, prop identity and visual style as structured constraints.
3. Shot-local action may change pose, gaze, expression and screen position without changing identity facts.
4. A location's layout/lighting changes require a new asset version or an explicit per-shot override with a reason.
5. Missing references produce blocking findings when the field is required by the selected template/target.
6. A new location first encountered in a script creates a pending asset and requests a reference image or an approved generated baseline before downstream shots can claim continuity.

## Conflict resolution

Classify constraints as immutable asset facts, shot-local intent, target capability limits or soft stylistic preferences. Detect direct contradictions (e.g. facing camera and back-to-camera at the same instant). If a valid time sequence resolves the conflict, represent it as timed beats. Otherwise emit a blocking `conflict_report` with both source paths and require human review. Never silently choose one side.

## Validation

Blocking:
- missing/duplicate IDs; dangling asset/template references;
- unpinned or unavailable asset versions under strict continuity mode;
- missing required reference image for a newly introduced location;
- incompatible target/model/template;
- impossible or contradictory simultaneous direction;
- missing timing for time-dependent video/animation tracks.

Advisory:
- possible screen-direction jump;
- abrupt lighting/color shift;
- optional camera continuity mismatch;
- low-confidence extracted template fields.

Findings use `rule_id`, `severity`, `entity_path`, `message`, `evidence` and optional `suggested_resolution`. Suggestions are never applied automatically when they alter locked facts.

## Provenance and audit log

Every compiled payload records: source shot revision, asset IDs+versions, template IDs+versions, compiler version, adapter version, target/model, normalized prompt/payload, validation findings, generation provider/job ID (when later available), output IDs, cost (when available), and human review status. Never store secrets or API keys.

## Acceptance tests

1. Same character asset/version used in 10 shots yields identical injected appearance constraints.
2. Changing a shot's action does not mutate the character asset.
3. A new location without a reference image is flagged and cannot pass strict continuity validation.
4. A revised location creates a new version; prior shots still resolve to the old version.
5. A video-only shot compiles without requiring a keyframe.
6. An image-only shot does not require a video prompt.
7. Native animation output contains structured tracks/keyframes, not only a prose prompt.
8. Contradictory simultaneous facing directions produce a blocking conflict.
9. A conflict expressed as sequential timed beats compiles successfully.
10. An imported prompt retains exact source text and links to its normalized template.
11. Missing source/license metadata is represented as unknown/review-required, not fabricated.
12. Identical inputs and compiler versions produce byte-equivalent normalized payloads.

## Delivery sequence

- P1: schemas, fixtures, validators.
- P2: Asset Bible resolver + immutable version pinning.
- P3: template registry + source importer.
- P4: independent image/video/native-animation compilers.
- P5: UI integration and provider adapters.
- P6: evaluation loop using approved outputs and failure labels.

## External research references

These projects are research inputs, not copied dependencies or endorsements:
- ChangJi: https://github.com/changji-ai/ChangJi
- AI Film Director: https://github.com/BitraAI/ai-film-director
- AI Video Production Editor: https://github.com/LudwigKienle/ai-video-production-editor
- Narrascape: https://github.com/zh683/narrascape
- Shotloom: https://github.com/bohu6888/shotloom

Record each imported pattern's original URL, commit/tag, license status and exact excerpt in the source registry before reuse.
