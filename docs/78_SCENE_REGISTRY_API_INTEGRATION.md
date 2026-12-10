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
  master establishing image approves the scene version and activates it. Rejecting a
  draft version does not deactivate the previously approved version.
- `POST /api/v1/scenes/{scene_id}/versions`: branch a new draft state (night, rain,
  season, damage) without overwriting the previously approved version. State metadata
  is structured (for example `time_of_day`, `weather`, `season`, `damage_state`).
- `POST /api/v1/scenes/{scene_id}/preflight`: validate a concrete ShotSceneBinding.

Scopes: `scenes:read`, `scenes:write`, `scenes:review`. Identity comes only from the
server-installed ExecutionAuthenticator; tenant/project IDs are never accepted in JSON.

## Persistence and concurrency

SQLite primary key is tenant + project + scene ID. Each scene record has a repository
revision and updates use `BEGIN IMMEDIATE` compare-and-swap. A same-name scene in another
project or a different scene ID remains a separate entity.

## Generation integration

The execution service loads each bound scene from the authoritative tenant/project
registry and runs preflight when issuing an authorization receipt and creating a job.
The worker repeats the check immediately before provider submission. The durable job
pins scene package/revision snapshots. The one-time authorization receipt also binds a
hash of those exact scene snapshots, so a scene change between user approval and job
creation invalidates the receipt. The signed provider-media resolver supports scene
references, rechecks approval/revision/hash when the provider fetches the URL, and the
worker attaches the approved master plus selected viewpoints as `resolved_scene_references`.
The master reference is included automatically even when a shot selects a more specific
viewpoint, so the video model always receives a stable spatial anchor. A requested
viewpoint must be explicitly present among the selected approved references, and an
optional `scene_state_id` must match the bound version's state ID.

Scene-bound generation requires `configure_scene_services` and `configure_asset_services`
to share the same content-addressed media store and signed HTTPS media gateway. A worker
running in a separate process must install the same scene repository and media resolver.

Remaining integration: screenplay scene detection/entity resolution, UI authoring and
reference approval, and ShotTake ledger fields for scene version/reference provenance.


## Server bootstrap

Use one shared media store for both scene uploads and Asset Bible references:

```python
media_store = LocalAssetMediaStore(data_root / "media")
configure_asset_services(
    app,
    repository=asset_bible_repository,
    media_store=media_store,
    provider_media_public_base_url="https://media.example.com",
    provider_media_signing_secret=provider_media_secret,
)
configure_scene_services(
    app,
    repository=SQLiteSceneRepository(data_root / "scenes.sqlite3"),
    media_store=media_store,
)
```

The HTTPS origin and signing secret are deployment configuration, not client input.
If scene and Asset Bible media stores differ, bootstrap fails rather than issuing
provider URLs for media the resolver cannot verify.
