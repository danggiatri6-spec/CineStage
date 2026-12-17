# CineStage

**CelStudio Foundation · AI Director · AI Keyframe Studio · AI Video Studio · Film Post-production**

CineStage is an AI live-action film-production upgrade built around CelStudio's native authoring and staging workflow. The director controls story, character relationships, stage blocking, action, camera and editorial intent; specialized AI engines create cinematic stills, realistic performances and finished films.

> Product principle: preserve the director's existing CelStudio workflow; let AI perform the visual realization.

## Foundation

CineStage preserves and extends the original CelStudio project/script/film model, scene and shot structure, character/set/prop library, 2D Stage, Puppet, animation channels, acting verbs and deterministic compilation. AI capabilities integrate through adapters rather than replacing those systems.

The user's AI-Virtual-Film-Studio repository contains selected CelStudio-derived adaptations and a source-reuse audit. AVFS's 3D/Blender engine is a source of optional reusable capabilities, not a substitute for CelStudio's native foundation.

## Core capabilities

- **CelStudio Stage:** preserve and improve spatial staging, characters, puppets, actions, camera and keyframes.
- **AI Director:** turn screenplays and story beats into structured CelStudio-compatible scenes, shots and acting actions.
- **Keyframe Studio:** generate, revise, lock and version cinematic stills independently.
- **Video Studio:** generate complete shots directly from text, references or structured direction—keyframes and animation guides are optional.
- **Performance Engine:** translate stage blocking into believable live-action performance; AI owns facial nuance, gaze and natural detail.
- **Asset Identity:** extend native characters, sets, props and references with immutable versions and generation provenance.
- **Vision QC:** check identity, wardrobe, orientation, gaze, hand/object contact and continuity.
- **Editorial:** review, assemble, cut, sound-design, subtitle and export.

## Three equal workflows

1. **Keyframe-first:** script → assets → shot plan → keyframes → approval → video → edit.
2. **Video-first:** script → assets → direction → video generation → continuity review → edit.
3. **Director hybrid:** CelStudio stage/blocking → keyframes or optional animation guide → AI live-action video → review.

No workflow is forced through keyframes, animation or a 3D renderer.

## Documentation

Start with the [complete documentation index](docs/README.md) for product, architecture, native runtime, AI provider, deployment and audit documents.

Start with [Product Vision](docs/00_PRODUCT_VISION.md), [Product Specification](docs/01_PRODUCT_SPEC.md), [Architecture](docs/02_SYSTEM_ARCHITECTURE.md), [CelStudio Foundation Audit](docs/21_CELSTUDIO_FOUNDATION_AUDIT.md), [Integration Gap Audit](docs/40_INTEGRATION_GAP_AUDIT.md), and [Development Rules](docs/18_DEVELOPMENT_RULES.md).

## Current status

The pinned CelStudio runtime adapter, native Series/Episode APIs, revision-safe timeline/action editing, Director Intent compiler, CelStudio preview bridge, calibrated Puppet IK subset, Asset Bible/version snapshots, and authorization-gated execution/job infrastructure are implemented in the development branch. The API app factory mounts the CelStudio, Asset Bible, and execution routers.

This is **not yet a complete production film-generation application**. The current frontend is primarily a CelStudio timeline/action and Asset Bible reference workspace. Verified production image/video provider transports, the end-to-end Director-to-generation UX, full multimodal QC, and finished editorial/export workflow remain outstanding. See the [Integration Gap Audit](docs/40_INTEGRATION_GAP_AUDIT.md) for evidence and MVP acceptance gates. Scorpio AI remains a reserved, fail-closed adapter until its official API contract is verified.

## Non-negotiable engineering principles

- Preserve CelStudio's native project and authoring workflow.
- Keyframe generation and complete-video generation are independent first-class capabilities.
- Assets and their versions are immutable and reusable across scenes.
- Direction is structured data, not only prompt prose.
- Paid generation requires explicit user approval; never silently call paid APIs.
- Preserve provenance: model/provider, parameters, prompts, asset versions, outputs, cost and review status.
- Internal debug colors/overlays must never leak into final generated imagery.
- Blender/3D may assist previs, but must not replace CelStudio or become a mandatory final-image path.
- Never commit API keys, credentials, private footage or user secrets.

## License

No repository-wide license is declared yet. Do not assume third-party code or assets are open for reuse until their license and attribution requirements are verified.
