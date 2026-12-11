# CineStage Documentation Index

> This index describes the documentation present on the `work/first-frame-review-workspace` development branch. It is not evidence that every described capability is implemented or production-ready. For implementation status, check the source, tests, CI and linked pull requests.

## Start here

1. [Product vision](00_PRODUCT_VISION.md) — mission, product boundaries and core workflows.
2. [Product specification](01_PRODUCT_SPEC.md) — personas, project hierarchy and module responsibilities.
3. [System architecture](02_SYSTEM_ARCHITECTURE.md) — CelStudio foundation, boundaries and architecture decisions.
4. [Development roadmap](16_DEVELOPMENT_ROADMAP.md) — phased delivery plan.
5. [Development rules](18_DEVELOPMENT_RULES.md) — engineering and contribution constraints.
6. [Canonical timeline](19_CANONICAL_TIMELINE.md) — frame-accurate editorial interchange model.
7. [Implementation status ledger](70_IMPLEMENTATION_STATUS.md) — evidence-based module status, current PR/CI facts, release blockers and acceptance gates.

## Product and application systems

- [Director system](03_DIRECTOR_SYSTEM.md)
- [Animation stage](04_ANIMATION_STAGE.md)
- [Asset Bible](05_ASSET_BIBLE.md)
- [Keyframe engine](06_KEYFRAME_ENGINE.md)
- [Video engine](07_VIDEO_ENGINE.md)
- [Performance engine](08_PERFORMANCE_ENGINE.md)
- [Continuity engine](09_CONTINUITY_ENGINE.md)
- [Editorial system](10_EDITORIAL_SYSTEM.md)
- [Provider architecture](11_PROVIDER_ARCHITECTURE.md)
- [Data model](12_DATA_MODEL.md)
- [API specification](13_API_SPEC.md)
- [UI/UX specification](14_UI_UX_SPEC.md)
- [Test plan](15_TEST_PLAN.md)

## CelStudio foundation and native runtime

- [CelStudio foundation audit](21_CELSTUDIO_FOUNDATION_AUDIT.md)
- [Pinned upstream version](22_CELSTUDIO_UPSTREAM_PIN.md)
- [CelStudio native API](23_CELSTUDIO_NATIVE_API.md)
- [Stage, puppet and rendering](24_CELSTUDIO_STAGE_PUPPET_RENDERING.md)
- [Director-to-CelStudio bridge](25_DIRECTOR_TO_CELSTUDIO_BRIDGE.md)
- [Puppet inverse kinematics](26_CELSTUDIO_PUPPET_IK.md)
- [CelStudio asset mapping](37_CELSTUDIO_ASSET_MAPPING.md)
- [CelStudio asset manifest](38_CELSTUDIO_ASSET_MANIFEST.md)
- [CelStudio asset version pins](38_CELSTUDIO_ASSET_VERSION_PINS.md)
- [Pinned CelStudio runtime](39_CELSTUDIO_PINNED_RUNTIME.md)
- [Native audio engine](41_CELSTUDIO_NATIVE_AUDIO_ENGINE.md)
- [CelStudio intelligence layer](42_CELSTUDIO_INTELLIGENCE_LAYER.md)
- [Native-first enhancement audit](45_CELSTUDIO_NATIVE_FIRST_ENHANCEMENT_AUDIT.md)

## Director, continuity and asset pipeline

- [Director Intent schema v1](21_DIRECTOR_INTENT_SCHEMA_V1.md)
- [Director execution engine v1](22_DIRECTOR_EXECUTION_ENGINE_V1.md)
- [Film continuity](27_FILM_CONTINUITY.md)
- [Asset continuity](28_ASSET_CONTINUITY.md)
- [Asset Bible compiler projection](29_ASSET_BIBLE_COMPILER_PROJECTION.md)
- [Asset media storage](30_ASSET_MEDIA_STORAGE.md)
- [Asset media attachment](31_ASSET_MEDIA_ATTACHMENT.md)
- [Asset Bible HTTP persistence](32_ASSET_BIBLE_HTTP_PERSISTENCE.md)
- [CPU scene extraction and remote VLM](32_CPU_SCENE_EXTRACTION_AND_REMOTE_VLM.md)
- [Scene review worker](33_SCENE_REVIEW_WORKER.md)
- [Integration gap audit](40_INTEGRATION_GAP_AUDIT.md)

## AI providers and generation execution

- [ComfyUI provider](30_COMFYUI_PROVIDER.md)
- [LTX provider](31_LTX_PROVIDER.md)
- [Provider media resolution](33_PROVIDER_MEDIA_RESOLUTION.md)
- [Provider media execution](34_PROVIDER_MEDIA_EXECUTION.md)
- [Signed provider media gateway](35_SIGNED_PROVIDER_MEDIA_GATEWAY.md)
- [Worker media bootstrap](36_WORKER_MEDIA_BOOTSTRAP.md)
- [AI video control manifest](48_AI_VIDEO_CONTROL_MANIFEST.md)
- [AI video capability negotiation](49_AI_VIDEO_CAPABILITY_NEGOTIATION.md)
- [AI character reference binding](56_AI_CHARACTER_REFERENCE_BINDING.md)
- [AI shot continuity validation](57_AI_SHOT_CONTINUITY_VALIDATION.md)
- [AI creative library](58_AI_CREATIVE_LIBRARY.md)

## Desktop, cloud and SaaS deployment

- [Desktop-to-cloud runtime](43_DESKTOP_TO_CLOUD_RUNTIME.md)
- [Execution worker boundary](44_EXECUTION_WORKER_BOUNDARY.md)
- [PC and cloud deployment architecture](45_PC_AND_CLOUD_DEPLOYMENT_ARCHITECTURE.md)
- [SaaS hardening audit fixes](65_SAAS_HARDENING_AUDIT_FIXES.md)

## First-frame review and generated-output workflow

- [Multi-reference first frame](66_MULTI_REFERENCE_FIRST_FRAME.md)
- [ComfyUI first-frame renderer](67_COMFYUI_FIRST_FRAME_RENDERER.md)
- [ComfyUI first-frame runtime](68_COMFYUI_FIRST_FRAME_RUNTIME.md)
- [First-frame review API](68_FIRST_FRAME_REVIEW_API.md)
- [Trusted reference resolution](68_FIRST_FRAME_TRUSTED_REFERENCE_RESOLUTION.md)
- [Generated output review and keyframes](69_GENERATED_OUTPUT_REVIEW_AND_KEYFRAMES.md)

## Audits and branch history

- [Open-source audit](17_OPEN_SOURCE_AUDIT.md)
- [Initial source audit](19_INITIAL_SOURCE_AUDIT.md)
- [Deep source audit](20_DEEP_SOURCE_AUDIT.md)
- [Branch consolidation and runtime boundaries](29_BRANCH_CONSOLIDATION_AND_RUNTIME_BOUNDARIES.md)
- [Stale PR compatibility audit](32_STALE_PR_COMPATIBILITY_AUDIT.md)

## Reading and status rules

- A specification describes intended behavior; it does not prove implementation.
- An audit is a point-in-time assessment. Re-check the current branch and commit before relying on it.
- A PR description records proposed changes; verify its merge state and CI before treating the work as integrated.
- Treat provider connectivity, cloud storage, multi-tenant isolation, deployment and real media generation as incomplete unless supported by current code and end-to-end evidence.
- The numbered filenames are historical and contain repeated prefixes and gaps. Do not infer implementation order or completion from document numbers.
- Update this index whenever a document is added, renamed or removed.
