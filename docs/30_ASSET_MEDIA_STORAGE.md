# 30. Asset media storage

## Contract

`cinestage.assets.media.AssetMediaStore` defines a provider-neutral boundary for
binary asset media. The initial `LocalAssetMediaStore` implementation stores
images by SHA-256 digest under a configured root directory.

- Supported formats: JPEG, PNG and WebP.
- Uploads must be non-empty bytes and stay within the configured size limit
  (20 MiB by default).
- Declared MIME type must be allow-listed and match the file signature.
- The SHA-256 digest is both the stable `reference_id` and content hash.
- Re-uploading identical bytes is naturally deduplicated.
- Reads re-hash content and fail if stored bytes have changed.
- Paths are derived only from validated digests; caller-supplied filenames and
  paths are never used.

Example:

```python
from cinestage.assets.media import LocalAssetMediaStore

media = LocalAssetMediaStore("/var/lib/cinestage/assets")
stored = media.put_image(image_bytes, mime_type="image/png")
image_bytes_again = media.read(stored.reference_id)
```

## Relationship to Asset Bible

Store the returned digest as `AssetReferenceImage.reference_id` and
`content_sha256`, together with the owning `asset_version_id`, semantic
`role`, and review/approval state. Approval remains a Director workflow; a
successful upload does not automatically approve an image.

The Asset Bible remains metadata and version authority. The media store owns
binary bytes. A future object-store adapter can implement the same protocol
without changing Director or CelStudio contracts.

## Security and current limitations

The local adapter is a storage primitive, not an HTTP upload endpoint. The
application must choose a private storage root, enforce authentication and
project-level authorization at its API boundary, and avoid exposing raw
filesystem paths. Signature checks are lightweight format guards, not a full
image decoder or malware scanner. Production deployments should add image
decoding/re-encoding, pixel/dimension limits, malware scanning where required,
and private signed-URL delivery.

No cloud bucket, public URL, or CelStudio synchronization is implied by this
implementation.


## Garbage-collection integration boundary

The current `AssetMediaStore` protocol intentionally has no delete operation. `LocalAssetMediaStore` provides content-addressed writes, verified reads and existence checks, but it does not provide a cross-process deletion fence. A naive `exists()` → `read()` → `unlink()` sequence is unsafe: another process can publish the same digest between the check and unlink, and an expired database lease cannot stop a stale worker from deleting after a new worker has acquired a claim.

The SQLite `asset_media_gc_claims` table is only a metadata-writer fence for participants using the same SQLite database. It is not a filesystem lock, object-store conditional delete, or distributed fencing token. The current local media store and any JSON-repository writer do not participate in it. Therefore no implementation may infer deletion permission from `claim_collectible_media_candidate()` alone.

Before adding destructive GC, the storage adapter must expose an atomic, storage-enforced operation (for example, conditional delete against an immutable object generation/version, or a per-digest lock respected by every writer and deleter) and verify the bytes' SHA-256 immediately before deletion. The protocol must define stale-worker rejection, lease recovery, retry after partial failure, and behavior when the same digest is re-uploaded. For cloud object storage, use provider generation/ETag preconditions rather than treating a database lease as an object lock. For desktop filesystems, implement and test a cross-process primitive on every supported OS; a process-local mutex is insufficient.

Until those guarantees exist, GC remains advisory and non-destructive.
