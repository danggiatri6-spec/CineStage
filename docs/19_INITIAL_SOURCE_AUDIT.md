# 19 · Initial Source Audit — Cel Studio and AVFS

Audit date: 2026-12-06  
Status: first-pass remote source inspection; not a local build, runtime test, security audit or complete line-by-line review.

## Repositories and inspected refs

### Cel Studio
- Repository: https://github.com/scorpile/CartoonAI
- Ref: `main`
- Repository metadata reports MIT license.
- Inspected: README, requirements, AGENTS, `celstudio/v2/` inventory, `direct.py`, `project.py`, `anim.py`, and `docs/en/FORMAT.md`.

### AVFS
- Repository: https://github.com/danggiatri6-spec/AI-Virtual-Film-Studio
- `main`: `3924d62fcf95499763ecfb788213f824a3ba020d`
- `work/ai-director-studio`: `6e4eae8c18a967fd20c7ab1688b4fe84a3030b4b`
- `work/mvp15-china-ai-provider-router`: `8200a670593514c46f4207ba2bf7f39878151427`
- Repository metadata reports no top-level license. `THIRD_PARTY_NOTICES.md` states that selected Cel Studio components/algorithms were incorporated/adapted under MIT and includes its notice.
- Inspected: README, ANTIGRAVITY handoff, THIRD_PARTY_NOTICES, prototype package layout, `director.py`, `semantic_scene.py`, `timeline.py`, `jobs.py`, `job_workers.py`, `planner.py`, `assets.py`, `bible.py`, and `video_gen.py`.

## Findings — Cel Studio

Cel Studio describes itself as a local 2D cut-out/puppet animation studio. Its film is structured data: library → scenes → shots → ordered actions. A deterministic CPU/Skia renderer evaluates the data and FFmpeg assembles video. The AI edits the script/data; it is not a diffusion/video-generation render loop.

Reusable design ideas:
- A readable, language-neutral film/action document.
- A Python authoring DSL that records high-level verbs as explicit actions.
- Channel-level keyframes with easing and per-channel timing offsets.
- Explicit actor/prop/shot targets and ordered actions.
- Reusable project libraries and series-level assets.
- Validation with precise paths and revision-aware saves.
- Contact sheets, frame inspection and visual review as part of the authoring loop.
- Agent-facing MCP/CLI operations for inspect → edit → validate → render.

Important constraints from the repository's own documentation:
- Alpha-stage 2D puppet animation, with rigs and art pieces tailored to the supported character proportions.
- No audio or lip-sync in the described baseline.
- CPU rendering path; UI testing is less complete than data/engine testing.
- Its deterministic renderer cannot create arbitrary photorealistic performances.

Decision:
- **Reuse concepts and selected, clearly bounded code only after dependency/license review.**
- Do not make the Cel Studio renderer the final CineStage image/video renderer.
- Build a CineStage Director DSL inspired by its action recording, timing and validation model, but make it renderer- and provider-independent.

## Findings — AVFS

AVFS has two distinct layers:
1. An older .NET solution with Second Life/UVW adapter projects and core/contracts/API projects.
2. A newer Python prototype under `prototype/`, with a React/TypeScript desktop/web UI.

The Python prototype contains meaningful capabilities:
- Film schema and validation.
- Deterministic timeline sampling, quaternion SLERP, reusable action clips and pose overrides.
- Gaze targeting, hand-contact IK and foot-lock evaluation.
- Character, environment and prop Bibles.
- A unified asset registry with SHA-256 and versioned media/structured assets.
- Keyframe planning and image/video provider adapters.
- Semantic scene objects, anchors, spatial relations and camera specs.
- SQLite-backed job persistence and worker executors.
- Continuity review and media assembly.

The MVP15 branch is a later branch than main at the time of this inspection. Do not treat main as the complete latest prototype. The MVP15 HEAD is `8200a670593514c46f4207ba2bf7f39878151427`.

## Risks and defects to investigate before migration

### A. Spatial relation semantics are conflated
In `semantic_scene.py`, the current relation solver handles `facing` and `reaching_toward` through the same subject-yaw assignment. These are different director controls:
- body orientation toward a partner;
- arm/hand target toward a person or prop;
- gaze target;
- contact/holding state.

The solver also marks some relations (for example left/right/near/holding families) verified without actually solving or geometrically validating them. The current AABB calculation is axis-aligned and does not account for object rotation. These areas need a redesigned constraint model and evidence-based validator.

### B. Paid-job approval must be enforced server-side
The inspected JobManager has states `queued`, `running`, `succeeded`, `failed`, `cancelled`. `submit_job()` inserts a queued job and dispatches it immediately when an executor is registered. The AI video worker invokes the provider's generation method.

Therefore, the job manager itself does not provide a dedicated `awaiting_approval` state or a built-in approval gate. Any UI confirmation alone is insufficient. CineStage must enforce consent, budget and provider authorization in the backend orchestration layer before dispatch, and should use idempotency plus provider-task reconciliation to prevent duplicate charges.

### C. Rendering architecture conflicts with CineStage's direction
AVFS includes Blender and deterministic rendering paths. CineStage may retain Blender as optional previs/reference generation, but the final AI live-action image/video path must not depend on Blender or a mandatory 3D render.

### D. Persistence/versioning needs deeper verification
The asset registry has versioning and content hashes, which are promising. However, inspect atomic writes, concurrent mutation, immutable approved versions, project portability, backup/restore and crash recovery before reuse. Semantic-scene file versioning and locking also need tests against all API mutation routes.

### E. License and provenance
AVFS repository metadata currently has no declared top-level license, while its third-party notice records Cel Studio-derived material. Do not redistribute AVFS wholesale or copy third-party-derived files into CineStage until the intended project license, attribution and file-level provenance are reconciled. Cel Studio's MIT license does not automatically license unrelated model weights, datasets or sample art.

## Preliminary reuse matrix

| Area | Recommendation | Reason |
|---|---|---|
| Cel Studio action DSL concepts | Reimplement/adapt selectively | Strong director authoring model; avoid 2D render coupling |
| Cel Studio deterministic renderer | Research/reference only | Not a photorealistic video engine |
| AVFS film schema/planner | Reuse concepts; refactor | Useful structured story/shot IR, but schema needs CineStage modes |
| AVFS timeline math | Candidate for selective reuse | Quaternion interpolation, action blending and target evaluation |
| AVFS gaze/contact/IK | Candidate for selective reuse after tests | Valuable previs/control signals; not final facial performance |
| AVFS semantic scene | Rework before reuse | Relation semantics and geometric validation need improvement |
| AVFS asset registry | High-priority audit candidate | Hashing/versioning aligns with Asset Bible needs |
| AVFS JobManager | High-priority audit candidate, not copy-ready | Persistence useful; missing approval state/gate |
| AVFS Provider adapters | Audit individually | Capability and cost behavior vary; check current APIs/terms |
| Blender integration | Optional adapter only | Must not be required for final image/video |
| AVFS desktop UI | Reference, not foundation decision | Need inspect current UI architecture and product fit |

## Recommended CineStage architecture decisions

1. Define a renderer-neutral Director IR: story beats, actor identity/version, scene geography, body facing, head facing, gaze, hand targets, contacts, props, action intervals and camera intent.
2. Keep Keyframe Engine and Video Engine as independent peers consuming shared assets and Director IR.
3. Treat Animation Stage as an optional authoring/preview adapter that exports clean structured guidance.
4. Build a backend Generation Orchestrator with mandatory approval states before paid dispatch.
5. Use immutable asset/generation artifacts with content hashes and explicit version pinning.
6. Keep AI-generated facial performance, eye movement and naturalistic hand detail in the AI performance/video path; use deterministic systems for intent, staging and measurable constraints.
7. Migrate only individually reviewed modules with tests, license/provenance notes and dependency isolation.

## Remaining audit work

- Compare the full diffs and file inventories of AVFS main, MVP15 and AI Director branches.
- Inspect JobManager recovery, retries, cancellation, concurrency and every API route that can submit a paid job.
- Audit asset registry atomicity, version immutability and global library behavior.
- Inspect planner prompts, schema validation and failure handling.
- Audit image/video provider adapters against current official API docs, pricing and terms.
- Inspect Electron/React app boundaries and local/remote execution.
- Run tests in a controlled local checkout and report actual results; remote source inspection alone is not test evidence.
- Complete file-level license and third-party dependency review before copying code.
