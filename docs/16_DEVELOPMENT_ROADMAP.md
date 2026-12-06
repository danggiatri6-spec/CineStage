# 16 · Development Roadmap

## Phase 0 — Specification and repository foundation
Agree on product scope, architecture boundaries, data contracts, UX flows, security and licensing policy. Deliver docs, decision records and contribution workflow.

## Phase 1 — Production core
Project/scene/shot model; Asset Bible with immutable versions; shot direction schema; persistent job manager; local media store; job center. No paid provider required.

## Phase 2 — Independent image and video vertical slices
Implement one image adapter and one video adapter behind contracts, initially with mocks and optional local providers. Ship keyframe-first and video-first paths independently. Add cost estimates and approval gates before hosted generation.

## Phase 3 — Director workspace
Script breakdown, shot planning, character relationships, spatial direction, camera and action timeline. Add structured validation and editable prompt preview.

## Phase 4 — Continuity and performance
Asset-conditioned performance workflows, review tooling, identity/wardrobe/prop/eyeline checks and explainable findings.

## Phase 5 — Optional Animation Stage
2D blocking, targets, camera, timing, optional rigs and guide export. Do not block video-first workflow on this phase.

## Phase 6 — Editorial and delivery
Timeline, FFmpeg integration, audio, subtitles, exports, project packaging and interchange.

## Phase 7 — Hardening
Windows installer, crash recovery, performance, accessibility, security, telemetry opt-in, localization and migration tests.

## Release gates
Each phase requires working vertical slices, tests, documented limitations and a demo project. Do not mark a provider/model as supported until tested against its current API and terms. Do not start broad integration before core contracts stabilize.
