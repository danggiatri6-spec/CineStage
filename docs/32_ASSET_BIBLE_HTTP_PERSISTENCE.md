# Asset Bible HTTP and Persistence

## What is now connected

- `LocalJsonAssetBibleRepository` stores versioned Asset Bible metadata under tenant/project/bible-scoped hashed keys.
- Writes are atomic within a single process and use optimistic `revision` checks.
- `AssetMediaService` stores image bytes separately and attaches a content-addressed reference to an exact asset version.
- Uploads remain unapproved. A separate reviewer action changes the approval flag and increments the Bible revision.
- The authenticated API exposes Asset Bible reads, reference uploads, reference review, and approved-reference preview.

## API

- `GET /api/v1/assets/bibles/{bible_id}` requires `assets:read`.
- `POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references?role=front` accepts raw image bytes and requires `assets:write`. `Content-Type` must be JPEG, PNG, or WebP; upload limit is 20 MiB.
- `POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references/{reference_id}/review` accepts `{ approved: true|false }` and requires `assets:review`.
- `GET /api/v1/assets/bibles/{bible_id}/media/{reference_id}` requires `assets:read` and serves only approved references with `Cache-Control: private, no-store`.

All routes obtain tenant, project, and user identity from the server-installed `ExecutionAuthenticator`; none accept identity fields from request bodies. The authenticated project ID is used as the repository partition. Missing authentication, scope, or configured adapters fail closed.

## Server bootstrap

Deployment code must install a trusted authenticator and call `configure_asset_services(app, repository=..., media_store=...)`. For local development, use `LocalJsonAssetBibleRepository` and `LocalAssetMediaStore` with separate private directories.

## Operational limits

- The JSON repository is a development/single-process adapter. Its revision lock is process-local; multi-worker or multi-host deployments must use a transactional database repository with compare-and-swap revision updates.
- The local media store is single-node storage. Multi-node deployments need shared object storage implementing `AssetMediaStore`.
- Image signature checks are not full decoding, malware scanning, or pixel-dimension validation.
- The preview endpoint is authenticated and private, but it is not a signed URL system and must not be passed directly to external model providers.
- Provider-side media resolution, CelStudio asset import, and signed/short-lived provider upload URLs remain future work. The API currently establishes safe metadata and media storage, not the full image-to-video path.

## Revision semantics

Every new reference and every changed approval state increments the Asset Bible revision once. A repeated upload of identical bytes to the same version is idempotent. Repository saves require the caller's expected revision and reject stale writes with HTTP 409.
