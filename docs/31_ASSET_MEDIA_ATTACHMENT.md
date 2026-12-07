# Asset Media Attachment Service

## Purpose

`AssetMediaService` connects the content-addressed image store to the versioned Asset Bible. It is the first application-level bridge between uploaded reference media and the immutable asset records used by Director compilation.

## Upload lifecycle

1. The caller selects an existing `asset_id` and exact `version_id`.
2. The media store validates the byte payload against the image MIME allowlist and stores it under its SHA-256 digest.
3. The service creates an `AssetReferenceImage` whose `reference_id` and `content_sha256` both match the stored object.
4. The new reference is appended to the selected version and the Asset Bible revision increments.
5. The reference is always created with `approved=False`. A separate review action must approve it before generation.

Retries of the same bytes against the same version are idempotent: they return the existing reference and do not increment the Bible revision.

## Important boundaries

- Uploading media never approves an asset version or reference image.
- The original Asset Bible object is not mutated; the service returns a new frozen model.
- The service accepts logical asset/version IDs, not filesystem paths or caller filenames.
- The service is a domain/application component, not yet a public HTTP upload endpoint. HTTP integration must first bind it to the project's authenticated authorization and persistence layer.
- Local storage is suitable for development and single-node deployments. A production multi-worker deployment should inject a durable shared object-store implementation of `AssetMediaStore`.
- The current signature checks are lightweight format checks, not full image decoding or malware scanning. Production upload ingress should add decoder-based validation, pixel/dimension limits, and content scanning.

## Next integration

The next step is to connect this service to the authenticated project asset repository, add explicit reference approval/rejection operations, and expose provider-facing media resolution without leaking local paths or public permanent URLs.
