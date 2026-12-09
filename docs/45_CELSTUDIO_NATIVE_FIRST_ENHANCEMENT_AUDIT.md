# CelStudio Native-First Enhancement Audit

**Date:** 2026-12-09  
**Pinned upstream:** `scorpile/CartoonAI@ebda4deae5753768e5b42136981799b6fcdbf466`  
**CineStage branch:** `feature/director-core-v1`

## Decision

CineStage must extend the pinned CelStudio runtime instead of recreating its production engine. Existing native project documents, compiler, authoring verbs, Stage/Puppet renderer, Studio UI and MCP operations are the production foundation. CineStage owns orchestration, AI model routing, cloud execution, identity/version extensions and director-facing workflows.

The preferred implementation order is:

1. Reuse an existing native CelStudio API.
2. If the native API is insufficient, add the missing capability to the CelStudio source under a tracked patch.
3. Expose that native capability through the thin CineStage adapter.
4. Build a CineStage-owned implementation only when the capability is genuinely outside CelStudio's production-engine responsibility.

## Verified upstream inventory

| Upstream source | Existing responsibility | CineStage action |
|---|---|---|
| `celstudio/v2/project.py` | Native script source, validation, deterministic compilation, series/episode inheritance, library and usage | Keep as source of truth; extend native schema only when required |
| `celstudio/v2/direct.py` | Acting verbs, Take/Shot/Prop abstractions, expression presets and deterministic action replay | Extend the native acting DSL; do not replace with prompt-only animation |
| `celstudio/v2/anim.py` | Keyframe interpolation and easing | Reuse and extend native animation channels |
| `celstudio/v2/puppet.py` | Puppet/rig channels and character drawing | Keep native rig and character model |
| `celstudio/v2/stage.py` | Stage composition and frame rendering | Keep as native compositor |
| `celstudio/v2/fx.py`, `gfx.py` | Stage effects, particles and graphics | Extend native effect pipeline |
| `celstudio/v2/api.py` | Application service, project/library/asset operations, previews and asynchronous video render jobs | Reuse service behavior; adapt job execution for cloud workers |
| `celstudio/mcp_server.py` | Agent-facing project, script, action catalogue, frame, contact-sheet and render operations | Reuse its operation surface as evidence and avoid duplicate tool implementations |
| `web/studio.js` | Existing browser authoring interface over the native script | Enhance this editor or share its native API; do not build a disconnected second editor |

## Existing CineStage overlap and boundary

| CineStage module | Current role | Required direction |
|---|---|---|
| `celstudio/native.py` | Version-pinned adapter to native project/compiler/Stage APIs | Keep thin; expose native APIs rather than translating their schema |
| `celstudio/intelligence.py` | Evidence-backed capability snapshot for AI | Discover only callable adapter operations and native catalogue entries |
| `editorial/timeline.py` | Canonical editorial timeline for generated/imported media and assembly | Do not replace CelStudio's native shot/action source; define a lossless bridge only where editorial assembly needs it |
| `editorial/audio.py` | Typed audio timeline domain model | Treat as a contract/prototype, not a finished second audio engine; move execution into a native CelStudio audio subsystem |
| `director/*` | Story intent, continuity, revisions and production planning | Compile into native CelStudio project/script operations |
| `execution/*` | Provider generation jobs and worker execution | Generalize task dispatch; native CelStudio rendering is a first-class task handler, not a fake AI provider |

## Verified adapter surface

The current `NativeCelStudioAdapter` already delegates to the pinned runtime for:

- Native project load, raw load, validate, compile and revision-guarded save.
- Series load/save, Episode listing and creation.
- Shared library catalogue, usage map and asset usage.
- Native action catalogue (verbs, channels, expressions and easing).
- Episode load/save and timeline compilation.
- Revision-guarded native Episode edits for shot duration, shot ordering and action add/update/remove.
- Native Stage frame rendering for standalone projects and Series Episodes.

The upstream MCP server also exposes higher-level workflows including project/series discovery, script read/check/save, action application, verb discovery, character inspection, library search, frame/contact-sheet preview and asynchronous video rendering. These are reuse candidates; their behavior should be wrapped rather than independently reimplemented.

## Confirmed gaps to implement in CelStudio

1. **Native audio subsystem:** audio tracks, clip placement, sample-clock conversion, fades, gain/pan, automation, dialogue synchronization, mixing and final mux/export. CineStage's current audio Pydantic models do not perform these operations.
2. **Production-grade timeline editor:** build on the native Script/Shot/Action model and extend the existing Studio UI with visual track editing, keyframe manipulation, undo/redo and revision-safe edits.
3. **Render task lifecycle:** expose native frame/shot/episode render operations as cancellable, progress-reporting tasks that can run locally or in cloud workers.
4. **Native export/finishing:** subtitles, audio mux, delivery profiles and deterministic final output should be implemented as native production pipeline capabilities.
5. **Action/rig authoring improvements:** extend existing verbs and rig channels for reusable acting templates, interaction constraints and more precise performance control.

## Non-goals

- Do not replace CelStudio's project/script/film schema with a parallel CineStage production schema.
- Do not recreate Puppet, Stage, interpolation, easing, action DSL or rendering in CineStage.
- Do not make AI mandatory for native animation or final rendering.
- Do not treat a model-generated video as the only production route.
- Do not fork a second, disconnected audio or timeline editor.
- Do not claim upstream capabilities are available unless the pinned runtime and adapter expose them.

## Acceptance gates

- Existing pinned CelStudio projects load, validate, compile, save and render without schema loss.
- AI and manual editing operate on the same native project/script and share revision control.
- Native frame/shot/episode rendering runs through the same task contract as other production jobs.
- Audio can be edited and rendered with all AI providers disabled.
- The native editor remains usable without CineStage AI services.
- Every CelStudio source modification is recorded as a patch against the pinned upstream commit and covered by native-runtime tests.
