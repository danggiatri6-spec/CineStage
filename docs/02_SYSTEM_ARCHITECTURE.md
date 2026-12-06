# 02 · System Architecture

## Architectural decision

**CelStudio is the foundation; CineStage is its AI live-action film-production upgrade.** The original CelStudio project is `scorpile/CartoonAI`. The user's AVFS repository already contains selected CelStudio-derived adaptations, but it is a separate 3D/Blender-oriented implementation—not a complete clone and not the canonical runtime for CineStage.

CineStage must preserve CelStudio's native project, series, episode, script, scene, shot, character/set/prop library, 2D Stage, Puppet, animation channels, authoring verbs and deterministic script-to-film compilation. New CineStage capabilities must integrate through explicit adapters and extensions. They must not create parallel project, stage, asset or timeline authorities.

See [CelStudio Foundation Audit](21_CELSTUDIO_FOUNDATION_AUDIT.md) for source evidence, module mapping and the migration plan.

## Architectural style

Modular monolith first, with stable internal interfaces and provider adapters. Split services only when scale or deployment needs justify it. Keep UI, domain logic, orchestration and model execution separate. Preserve the upstream CelStudio workflow and progressively enhance it rather than replacing it.

## Proposed stack

- Desktop: Electron + React + TypeScript, preserving/adapting CelStudio's existing studio interactions.
- Backend: Python + FastAPI/Pydantic adapters around the native CelStudio project and rendering APIs.
- Persistence: retain native project files as the authoring source of truth; add indexed metadata/repositories without breaking project portability. PostgreSQL-compatible repository layer only when required.
- Media: filesystem/object storage with metadata, content hashes and immutable generation artifacts.
- Media processing: FFmpeg; OpenTimelineIO-compatible editorial interchange.
- Native previs: CelStudio 2D Stage and Puppet runtime.
- Optional previs: AVFS/Blender 3D adapter for cases where 3D spatial solving or rigging materially improves direction. It is never the mandatory final-render path.

## Foundation and extension layers

1. **CelStudio Foundation**
   - Native project/series/episode and script/film compiler.
   - Scene, shot, character, set, prop and reference semantics.
   - 2D Stage, Puppet, channel animation, easing, expressions and render preview.
   - Recorded acting verbs and deterministic keyframe/channel generation.
   - Existing project format and studio workflow compatibility.

2. **Director Intelligence Adapter**
   - Screenplay, story beats, character objectives, blocking and shot design.
   - Compile intent into native CelStudio scenes, shots and action verbs.
   - Extend semantics for actor relationships, world/stage coordinates, screen direction, eyelines, hand targets, contact and prop handoffs.
   - Keep human-readable authoring intent separate from compiled animation channels.

3. **Asset Identity Extension**
   - Extend native characters/sets/props/references with immutable version IDs, identity sheets, wardrobe and generation provenance.
   - Resolve every shot against the same authoritative library.
   - Existing Asset Bible models must adapt to this layer rather than become a parallel asset database.

4. **Generation Orchestrator**
   - Job lifecycle, approvals, retries, budgets, routing and provider capability negotiation.
   - Immutable input snapshots and provenance.
   - Paid jobs require explicit approval.

5. **AI Image Engine**
   - Character/environment/prop reference generation and cinematic keyframes.
   - Keyframes are independently creatable, editable, versioned and reviewable.

6. **AI Video Engine**
   - Text-to-video, reference-to-video and keyframe-conditioned video.
   - Full-shot video generation is a first-class workflow and does not require keyframes or stage animation.
   - CelStudio Stage/Puppet output can guide spatial layout and action when useful, but is not a required video input.

7. **Performance and Vision**
   - Translate CelStudio action/blocking into model-readable performance direction.
   - AI handles facial nuance, eye movement, skin/hair detail and naturalistic performance.
   - QC checks identity, orientation, gaze, hand/object contact, wardrobe, props and continuity.

8. **Optional AVFS/Blender Adapter**
   - Reuse selected AVFS 3D capabilities (IK, spatial solving, camera/orientation, Blender previs/rendering) behind a compatibility boundary.
   - AVFS film JSON is an adapter format only; it must not become a second project source of truth.
   - Never remove or replace CelStudio's native 2D stage to make room for this adapter.

9. **Editorial Core**
   - Takes, selects, canonical editorial timeline, transitions, audio, subtitles and exports.
   - Editorial consumes approved media and does not mutate source generations.

10. **Provider Adapters**
    - Local and hosted inference APIs, including a reserved Scorpio AI provider slot.
    - Providers implement interfaces and must not own project truth.

## Dependency direction

Studio UI → application services → CelStudio compatibility/domain adapters → native project/compiler/stage APIs. Director, asset and editorial extensions depend on stable adapter contracts. Provider adapters implement generation interfaces and must not own project truth. Engines consume immutable generation requests and return artifacts plus metadata.

## Data ownership and compatibility

- Native CelStudio script/project data remains the editable source of truth.
- Compiled `film.json` and evaluated stage frames are derived artifacts.
- CineStage Director Intent is a structured extension/compilation input, not a competing project document.
- Asset Bible identities map to native library IDs and versioned references.
- AVFS film documents are translated at the adapter boundary only.
- Every extension preserves unknown upstream fields where safe and reports unsupported fields; no silent lossy conversion.
- Database stores indexes, revisions, jobs, hashes and relationships; project files and media remain portable.
- Each generated artifact is immutable; revisions create new artifacts.

## Job lifecycle

queued → awaiting_approval → submitted → running → succeeded | failed | cancelled. Jobs record retry lineage and partial artifacts. Paid jobs remain awaiting_approval until the user confirms estimated cost and provider/model.

## Reliability

- Persist before dispatch.
- Idempotency keys prevent duplicate paid submissions.
- Worker leases and heartbeats recover interrupted jobs.
- Retries are bounded and classified by error type.
- Cancellation is best-effort and its final state is recorded.
- Store structured logs with secret redaction.
- Never interpret a timeout as proof that a remote provider did not charge; reconcile provider job status first.

## Deployment modes

Local desktop with local workers; desktop with remote provider APIs; optional self-hosted server with multiple workers. Keep secrets in OS credential storage or server-side secret manager, never project JSON or source control.
