# 02 · System Architecture

## Architectural style
Modular monolith first, with stable internal interfaces and provider adapters. Split services only when scale or deployment needs justify it. Keep UI, domain logic, orchestration and model execution separate.

## Proposed stack
- Desktop: Electron + React + TypeScript.
- Backend: Python + FastAPI + Pydantic.
- Persistence: SQLite initially; PostgreSQL-compatible repository layer.
- Media: filesystem/object storage with database metadata.
- Media processing: FFmpeg; OpenTimelineIO-compatible editorial interchange.
- Optional previs: 2D stage and optional Blender integration. Neither is a mandatory final render path.

## Logical components
1. **Project Core:** projects, scripts, scenes, shots, revisions.
2. **Director Core:** beats, objectives, blocking, camera and shot intent.
3. **Asset Core:** identity, versioning, references and dependency graph.
4. **Generation Orchestrator:** job lifecycle, approvals, retries, budgets and routing.
5. **Image Engine:** asset/reference/keyframe generation.
6. **Video Engine:** text-to-video, image-to-video and keyframe-conditioned video.
7. **Performance Engine:** acting/performance transfer and naturalistic live-action generation.
8. **Animation Core:** optional staging, rigging, camera and motion guide.
9. **Vision Core:** analysis, tracking, identity/wardrobe/prop continuity checks.
10. **Editorial Core:** takes, timeline, audio, subtitles and export.
11. **Provider Adapters:** local and hosted inference APIs.

## Dependency direction
UI → application services → domain models/interfaces. Provider adapters implement interfaces and must not own project truth. Engines consume immutable generation requests and return artifacts plus metadata. Editorial reads approved media and never mutates source generations.

## Persistence boundaries
Database stores structured metadata, state, references, hashes and relationships. Media store holds binary images/video/audio and sidecars. Each artifact is immutable; a new generation creates a new artifact. Use content hashes and explicit asset-version IDs.

## Job lifecycle
queued → awaiting_approval → submitted → running → succeeded | failed | cancelled. Jobs also record retry lineage and partial artifacts. Paid jobs must remain awaiting_approval until the user confirms estimated cost and provider/model.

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
