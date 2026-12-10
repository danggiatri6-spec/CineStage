# Scene Continuity P0 — Persistence and API Integration

This increment adds a tenant/project-scoped SQLite scene registry and authenticated
scene API. It reuses the existing AssetMediaService storage adapter for image bytes;
no second image store is introduced.

## API

- `POST /api/v1/scenes`: register a new scene and draft initial version. New scenes
  must begin in `reference_required`; clients cannot mark them approved.
- `GET /api/v1/scenes/{scene_id}`: read only inside the authenticated tenant/project.
- `POST /api/v1/scenes/{scene_id}/versions/{version_id}/references?role=...`:
  upload JPEG/PNG/WebP (20 MiB maximum). The existing content-addressed media store
  verifies MIME signature and computes SHA-256. New references are pending approval.
- `POST .../references/{asset_id}/review`: explicit human approval. Approving the
  master establishing image approves the scene version and activates it.
- `GET /api/v1/scenes/{scene_id}/preflight/{shot_id}`: scene readiness inspection.

Scopes: `scenes:read`, `scenes:write`, `scenes:review`. Identity comes only from the
server-installed ExecutionAuthenticator; tenant/project IDs are never accepted in JSON.

## Persistence and concurrency

SQLite primary key is tenant + project + scene ID. Each scene record has a repository
revision and updates use `BEGIN IMMEDIATE` compare-and-swap. A same-name scene in another
project or a different scene ID remains a separate entity.

## Important current boundary

This API increment provides persistence, upload and human approval. The generation
service still needs the next integration step to load the authoritative scene package
for every shot binding and reject missing/unapproved references both when issuing an
authorization receipt and immediately before provider submission. Until that gate is
wired, do not treat this API alone as generation protection.
