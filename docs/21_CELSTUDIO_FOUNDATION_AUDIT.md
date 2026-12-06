# CelStudio Foundation Audit & CineStage Integration Decision

**Date:** 2026-12-06  
**Repositories reviewed:**
- Original reference: https://github.com/scorpile/CartoonAI
- Existing adaptation: https://github.com/danggiatri6-spec/AI-Virtual-Film-Studio
- Target product: https://github.com/danggiatri6-spec/CineStage (branch: feature/director-core-v1)

## 1. Executive conclusion

The user's GitHub already contains a CelStudio-derived implementation effort in **AI-Virtual-Film-Studio**. It is not a full GitHub fork or a complete clone of the original repository. The AVFS repository's own audit and provenance matrix identify the original reference as `scorpile/CartoonAI`, and record selected source adaptations.

The important distinction is:

- **CelStudio / CartoonAI** is the original 2D stage-and-puppet production framework.
- **AI-Virtual-Film-Studio (AVFS)** is a separate 3D/Blender-oriented film engine that adapted selected CelStudio project, animation and server patterns. Its own README says CelStudio is a workflow reference, not a runtime dependency.
- **CineStage** is the target product and should now correct its architecture to preserve and extend the original CelStudio authoring/staging workflow, while treating AVFS's 3D/Blender capabilities as optional reusable technology—not as a replacement foundation.

This is a product architecture decision, not a claim that the original CelStudio source has already been completely integrated into CineStage.

## 2. Repository evidence

### 2.1 Original CelStudio

The original repository contains these core modules:

| Path | Responsibility |
|---|---|
| `celstudio/v2/stage.py` | 2D stage composition and rendering |
| `celstudio/v2/puppet.py` | Character puppet/rig channels and drawing |
| `celstudio/v2/anim.py` | Animation tracks, interpolation and easing |
| `celstudio/v2/direct.py` | High-level acting verbs compiled into channel keyframes |
| `celstudio/v2/project.py` | Script authoring, validation, scene expansion and deterministic film compilation |
| `celstudio/v2/api.py` | Application/service layer and studio-facing project operations |
| `celstudio/mcp_server.py` | Agent-facing project inspection, edits, rendering and delivery tools |
| `web/studio.js` | Browser-based production UI |
| `skills/cartoon-production/SKILL.md` | Production workflow for agents |

### 2.2 Existing AVFS adaptation

AVFS contains `docs/architecture/CEL_REUSE_AUDIT.md`, `docs/architecture/CEL_REUSE_MATRIX.md`, `docs/cel-studio-integration-review.md`, and `THIRD_PARTY_NOTICES.md`. These explicitly identify `scorpile/CartoonAI` as the CelStudio reference.

The AVFS provenance matrix records:
- `celstudio/v2/anim.py` adapted into `prototype/src/avfs/easing.py`.
- `celstudio/server.py` HTTP handler and byte-range streaming patterns adapted into `prototype/src/avfs/server.py`.
- `project.py`, `mcp_server.py` and the Web Studio shell were substantially reimplemented or independently written, rather than copied as complete modules.
- `direct.py`, the original full stage/puppet renderer, the full authoring UI and the agent production skill were not fully ported.
- AVFS intentionally excluded the original Skia 2D renderer modules in favour of its own Blender-based 3D engine.

The AVFS README explicitly describes CelStudio as a workflow reference rather than a runtime dependency. Therefore AVFS is **CelStudio-inspired/adapted**, not a complete CelStudio clone.

### 2.3 CineStage baseline

CineStage already has separate Director Intent, revision, Asset Bible, execution/provider and editorial timeline modules. These are useful capabilities, but the current architecture does not define an adapter to CelStudio's native project/script/scene/shot/puppet/stage model. Building more parallel project, stage, animation or asset systems before defining that adapter would create schema and workflow duplication.

## 3. High-value original CelStudio capabilities to preserve

### A. Authoring source and deterministic compilation

CelStudio separates human/AI-editable `script.json` from compiled `film.json`. The script is the source of truth; the compiled film is derived output. The project compiler validates actions and reports precise `ScriptError.path` locations.

**CineStage decision:** preserve this source/compiled distinction. CineStage's Director Intent should become a compatible extension or adapter over the native script model—not a competing project format that replaces it.

### B. Scene and series inheritance

CelStudio supports shared series libraries for characters, sets and props; inherited references and defaults; local episode overrides; and warnings when an episode shadows a shared asset.

**CineStage decision:** map Asset Bible identities and version references onto CelStudio's library and reference system. Do not create a second, disconnected asset authority.

### C. Acting DSL and animation intelligence

`direct.py` provides:
- `@recorded` to record top-level acting verbs as readable actions.
- `Take`, `Shot`, `Prop` and `Film` authoring abstractions.
- `call_verb` for deterministic action replay.
- `EXPRESSIONS` for structured facial-expression presets.
- `LAGS` for overlapping action: gaze/eyes lead; head, shoulders, arms and hands follow.
- Arm-arc interpolation that avoids implausible straight-line movement through the torso.

**CineStage decision:** preserve verbs as the editable semantic layer and compiled channels as the deterministic execution layer. Extend this with world-space targets, two-character interaction constraints, hand-to-target direction, contact/prop handoff and camera-relative blocking. Do not discard the existing DSL in favour of prompt-only animation.

### D. Studio and agent workflow

The original MCP server wraps project, service and stage operations. Its production discipline is: discover project/assets → read script → inspect available verbs → apply a revision-aware shot edit → render and inspect frames/contact sheets → deliver video.

**CineStage decision:** retain shot-scoped, revision-aware editing and visual review. Add image/video generation as production tools alongside—not instead of—the stage renderer.

## 4. Correct CineStage architecture

The intended foundation and extension boundaries are:

1. **CelStudio Compatibility/Foundation Layer**
   - Native project, series, episode, script, scene, shot and library semantics.
   - Native 2D Stage, Puppet, animation channels, easing and render preview.
   - Native authoring verbs and deterministic script-to-film compilation.
   - Existing user-facing editing workflow and project files remain readable.

2. **Director Intelligence Adapter**
   - Converts screenplay/story intent into CelStudio-compatible scenes, shots and recorded actions.
   - Adds structured blocking, actor-to-actor relationships, screen direction, gaze targets, hand targets, contact and prop state transitions.
   - Preserves source references and compiler diagnostics.

3. **Asset Identity Extension**
   - Extends CelStudio characters/sets/props/references with immutable version IDs, identity sheets, wardrobe and generation provenance.
   - Uses one authoritative identity resolution path; no competing asset registry.

4. **AI Image Engine**
   - Generates character, environment, prop and shot/keyframe images from approved references and structured direction.
   - Keyframe generation remains an independent deliverable.

5. **AI Video Engine**
   - Generates complete shots directly from text/reference/direction, or animates approved keyframes.
   - Does not require a CelStudio render or Blender render as input in every workflow.
   - Treats stage animation as an optional spatial/action guide when it improves controllability.

6. **Optional AVFS/Blender Adapter**
   - Reuses selected 3D assets, IK, spatial solving, camera, orientation and rendering features where they solve a concrete gap.
   - Must translate through explicit adapters; AVFS film JSON must not become a second source of truth.

7. **Vision QC and Editorial**
   - Checks identity, wardrobe, spatial relationships, gaze, hand/object contact and continuity.
   - Manages takes, timeline, sound, subtitles and exports.

## 5. Priority audit-to-development map

| Priority | Work | Acceptance condition |
|---|---|---|
| P0 | CelStudio project/script/film compatibility | Existing projects load, validate, compile and save without schema loss |
| P0 | Preserve Stage/Puppet/animation UI and runtime | Existing stage workflows remain usable; no forced migration to Blender |
| P0 | Two-character blocking and interaction | Actor facing, gaze and hand targets are explicit and testable in world/stage coordinates |
| P0 | Asset identity bridge | Characters, sets, props and references resolve to one stable identity/version |
| P1 | Director-to-CelStudio action compiler | Story beats compile to readable verbs and deterministic channels |
| P1 | AI keyframe generation | References and generated frames are versioned and independently reviewable |
| P1 | AI video generation | Full-shot video and keyframe-conditioned video both work as independent paths |
| P1 | Vision continuity review | Identity, orientation, contact and prop continuity issues are reported with timestamps |
| P2 | Optional AVFS/Blender adapter | 3D previs/IK adds value without replacing native CelStudio semantics |
| P2 | Editorial finishing | Approved takes assemble into final film with audio, subtitles and export metadata |

## 6. Explicit non-goals

- Do not replace CelStudio's native stage with a new independent stage system.
- Do not force every video through keyframes, animation or Blender.
- Do not maintain parallel project/asset/timeline authorities without adapters.
- Do not assume AVFS's 3D engine is a complete substitute for CelStudio's 2D puppet/stage system.
- Do not port code blindly: preserve upstream license notices and verify compatibility/tests for every adaptation.

## 7. Source references

- Original project: https://github.com/scorpile/CartoonAI
- AVFS adaptation: https://github.com/danggiatri6-spec/AI-Virtual-Film-Studio
- AVFS reuse audit: `docs/architecture/CEL_REUSE_AUDIT.md`
- AVFS provenance matrix: `docs/architecture/CEL_REUSE_MATRIX.md`
- AVFS integration review: `docs/cel-studio-integration-review.md`
- CineStage target branch: `feature/director-core-v1`

**Bottom line:** CineStage should become an AI live-action film-production upgrade built around CelStudio's original authoring and staging system. AVFS contributes selected 3D and production infrastructure; it does not redefine the foundation.


## 8. First compatibility implementation

The first safe integration boundary is now implemented at `backend/src/cinestage/celstudio/compat.py`.

It intentionally wraps rather than rewrites native project documents:
- Preserves all unrecognized upstream fields.
- Removes the CineStage namespace from the native payload before hashing.
- Stores CineStage extensions under a dedicated `cinestage` object.
- Supports namespaced extension payloads without mutating native project data.
- Rejects documents that cannot be identified as a plausible CelStudio project rather than guessing a schema.

Tests are in `backend/tests/test_celstudio_compat.py` and cover lossless round-trip, extension isolation, unrecognized documents and invalid extension namespaces.

**CI:** GitHub Actions run #130 completed successfully, including the Director Core backend test step. This verifies the new compatibility boundary against the current backend test environment; it does not yet prove full upstream CelStudio runtime integration.

## 9. Next implementation gate

Before importing the native renderer or compiler, pin the exact upstream CelStudio revision and inspect its project schema and dependencies. Then implement version-specific read/compile/render adapters with fixture projects from the upstream repository. Do not copy or migrate the full UI/runtime until license and dependency compatibility are documented.
