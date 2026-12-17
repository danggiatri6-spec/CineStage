# Generated Output Review and Asset Bible Keyframes

## Purpose

A completed video is a generated deliverable, not an Asset Bible reference image. CineStage keeps the MP4 as a content-addressed video artifact and only imports a selected still frame into an Asset Bible after an explicit creator action.

## Output provenance

A successful execution job stores provenance next to its output descriptor:

- execution job, attempt, provider job, provider/model and route;
- execution input SHA-256 and canonical prompt-package SHA-256;
- trusted Director revision ID and content SHA-256;
- AssetSnapshot identity, version and SHA-256;
- Visual Style Bible version, when supplied;
- approved first-frame review ID and content SHA-256, when supplied;
- `review_status=pending_review`.

This field is a review lifecycle marker. It does not grant approval, change Asset Bible state, or authorize subsequent generations.

## Media integrity

The LTX persister downloads from exact allow-listed HTTPS hosts, rejects redirects, bounds response bytes, validates MP4 content type and ISO-BMFF signature, hashes the downloaded bytes, and stores by SHA-256. Provider-reported model, duration, resolution and FPS are retained as descriptive technical metadata; they are not used as proof of media identity.

## Keyframe import

The authenticated route is:

`POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references/from-job/{job_id}`

Request body:
- `expected_revision`: optimistic Asset Bible revision;
- `timestamp_seconds`: frame extraction time;
- `role`: creator-selected Asset Bible reference role;
- `view`: optional creator label.

The route requires both `assets:write` and `execution:read`. It checks tenant/project access through the execution job lookup, requires a successful job with pending-review provenance, validates the content-addressed video URI/hash binding, extracts one JPEG through a bounded FFmpeg adapter, and stores the JPEG in the content-addressed image store.

The resulting AssetReferenceImage is always `approved=false`. It records the source job, source video hash and extraction timestamp in its notes. A creator must use the existing reference review endpoint to approve it. Locked AssetVersions reject direct import; creators must explicitly create an editable version first.

## Runtime requirement

The keyframe route uses `app.state.video_keyframe_extractor` when configured; otherwise it constructs `FFmpegKeyframeExtractor` using the `ffmpeg` executable on PATH. Production deployments should pin and monitor the FFmpeg build and configure resource limits. The extractor invokes FFmpeg without a shell, streams MP4 bytes over stdin, bounds input/output size and runtime, and validates JPEG boundary markers.

## Not yet claimed

- No automatic keyframe selection or AI quality ranking.
- No automatic approval, locking, or generation-ready promotion.
- No MP4 insertion into the image-only Asset Bible reference collection.
- No production cloud object-store or FFmpeg worker deployment is implied by this API contract.
