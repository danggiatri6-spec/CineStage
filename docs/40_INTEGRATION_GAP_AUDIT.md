# CineStage Integration Gap Audit

**Audit date:** 2026-12-09  
**Audited branch:** `feature/director-core-v1`  
**Audited HEAD:** `4b713ded96c7bd64c00d284e05f2d3147d7bb9d9`

This audit distinguishes implemented backend primitives from user-accessible, end-to-end production workflows. A module, route, mock test, or interface contract is not evidence that a real model can generate a deliverable.

## Executive result

CineStage has a substantial backend foundation. The Director API mounts the CelStudio project and Series routers, Asset Bible routes, and Execution routes. Director Intent compilation, native CelStudio preview bridging, calibrated Puppet IK helpers, immutable asset snapshots, authorization receipts, durable job state, worker leases, and provider-media resolution are present.

However, the repository is **not yet a complete AI film-production application**. The current React application is primarily a CelStudio Series/Episode timeline and action editor with Asset Bible reference-image management. It does not yet expose the complete Director Plan → review → authorization → job submission → take review → editorial delivery workflow. The provider registry has a mock provider and a reserved Scorpio AI seam, not a verified production image/video transport.

## Capability matrix

| Capability | Backend evidence | User-facing / production status |
|---|---|---|
| CelStudio native runtime | Pinned source bootstrap, native adapter, project/Series/Episode APIs, real upstream smoke tests | Foundation integrated; deployment still needs configured trusted project roots |
| Native Stage preview | Native frame rendering endpoint and smoke tests | Available as preview; not a finished film renderer |
| Director Intent / Plan | Typed Intent, validation, compilation endpoint and plan compiler | Backend compilation available; full authoring/review UX absent |
| Director → CelStudio | Conservative preview bridge with explicit projection and asset mapping | Preview only; does not persist by default |
| Puppet / hand IK | Native rig anchor solver, hand contact and constrained prop handoff | Partial supported subset; remaining cases intentionally surface review findings |
| Asset Bible | Versioned assets, references, media storage, snapshot and native manifest pins | Backend features present; frontend management is partial |
| Execution engine | Durable SQLite jobs, auth receipts, idempotency, retries, polling, lease heartbeat and cancellation | Backend service/API present; production deployment wiring and operator UI remain |
| Image generation | Generic route/job contracts can represent keyframe route | No verified production image provider or end-to-end image-generation UX established |
| Video generation | Generic route/job contracts can represent video route | No verified production video provider or end-to-end video-generation UX established |
| Scorpio AI | Environment configuration and fail-closed adapter seam | Reserved only; official API contract and transport are not implemented |
| Provider media | Signed media resolver and worker bootstrap helper | Local adapters are single-node; shared production storage and vendor upload adapters remain |
| Vision QC | Continuity concepts and some validation primitives | No complete multimodal QC pipeline with evidence artifacts established |
| Editorial / delivery | Canonical editorial timeline data model | No complete FFmpeg-backed edit, audio/subtitle, export and packaging workflow established |
| Frontend | React app with Series/Episode connection, timeline, action catalogue/editor, Asset Bible references | Not yet a complete director/producer/operator application |

## Verified integration facts

1. `cinestage.director.api.create_app()` mounts execution, CelStudio project, CelStudio Series/Episode, and Asset Bible routers. The earlier concern that these routers were not mounted is resolved in the current branch.
2. The Director compile endpoint validates Intent and creates provider-neutral execution plans. Compilation is not generation authorization.
3. The CelStudio Director Bridge endpoint returns an unsaved preview Script. It requires explicit actor-to-character mapping and calibrated 2D projection.
4. The IK solver uses native Puppet anchors and supports a conservative subset of hand targets, paired hand contact, handoffs and prop ownership. It explicitly rejects unsupported coordinate frames and physical constraints rather than fabricating rig channels.
5. The execution service enforces authoritative Asset Bible snapshots, explicit authorization receipts, immutable plan binding and provider-media checks.
6. Scorpio AI remains disabled/fail-closed until its official API contract is available. No URL, authentication scheme or request body is guessed.
7. The React app does not currently provide the complete production path from Director Intent authoring through real provider execution and editorial export.

## P0 blockers to a usable MVP

### P0.1 Production provider vertical slices
Implement and contract-test one real image provider and one real video provider, each with:
- documented current API contract and supported model/capability declaration;
- credential injection from a secret manager;
- submit, poll, cancel, idempotency and timeout reconciliation;
- reference-image upload or signed-URL support as required by that vendor;
- normalized output artifacts, metadata, cost and failure states;
- no paid API calls in tests.

Scorpio AI can be one of these only after its official API contract is supplied and verified. Until then, keep its seam reserved and fail closed.

### P0.2 End-to-end Director production UX
Add a connected UI flow for:
- author/edit/validate Director Intent;
- compile and inspect route-specific PromptPackages and unsupported-capability findings;
- preview the CelStudio bridge Script and Stage frame;
- choose keyframe-only, video-only or hybrid route;
- show pinned asset versions, references, cost estimate and approval status;
- issue explicit authorization and submit an idempotent job;
- monitor jobs, inspect logs/errors, retry/cancel and review generated takes.

Keyframe-only and video-only must each work without the other route. Hybrid must share the same pinned asset snapshot.

### P0.3 Persisted native integration and deployment bootstrap
Complete a documented runtime bootstrap that configures trusted CelStudio project/Series roots, authenticator, revision store, Asset Bible repository/media store, execution service/provider registry, and worker process. Add an integration test that starts the configured app and exercises the full authenticated flow against a real pinned CelStudio fixture. Keep API and worker media resolvers configured independently.

### P0.4 Artifact and editorial handoff
Persist generated media as immutable artifacts with content hashes, route/model/input provenance, asset snapshot pins and review state. Provide at minimum a reliable first-cut assembly/export path before claiming editorial completion.

## P1 completion work

- Expand rig mapping and coordinate calibration based on real production character assets; visually validate solved actions through native Stage renders.
- Build evidence-based multimodal QC for identity, wardrobe, gaze, screen direction, prop ownership, contact and temporal continuity.
- Implement non-destructive take selection, timeline editing, audio/subtitles and FFmpeg export.
- Replace single-node JSON/local media adapters where deployment requires multi-user or multi-worker operation.
- Add Windows packaging, restart/recovery, backup/restore, security hardening and a demo project acceptance suite.

## Acceptance gates

CineStage may be called an **MVP** only after all are demonstrated in one reproducible demo project:

1. Existing CelStudio Series/Episode loads and edits without flattening inherited assets or losing unknown fields.
2. Director Intent compiles and the bridge preview renders through the pinned native Stage.
3. Keyframe-only generation completes with a real image provider, review and immutable artifact.
4. Video-only generation completes with a real video provider without requiring a keyframe or Stage guide.
5. Hybrid generation uses the same pinned asset snapshot and retains Stage guidance as optional input.
6. Authorization, cost approval, queue, polling, cancellation, retry and restart behavior are exercised.
7. At least a basic approved-take assembly/export is produced and its inputs are traceable.

A successful TypeScript build or backend unit-test suite is necessary but does not substitute for these acceptance gates.
