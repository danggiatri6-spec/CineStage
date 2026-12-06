# 29. Asset Bible → generation snapshot

## Purpose

The Asset Bible is the canonical project-level registry for versioned characters,
sets, props and wardrobe. Director compilation consumes a frozen
`AssetSnapshot`; it must not read mutable "latest" assets during compilation.

`AssetSnapshot.from_asset_bible(bible)` is the projection boundary:

- Requires every asset in the Bible to have an active version.
- Requires active versions to be approved.
- Requires continuity-locked assets to have locked active versions.
- Copies the active version ID, content hash, canonical name and description.
- Exposes only reference images explicitly marked approved.
- Carries the Bible ID and revision into the snapshot identity.
- Rejects multiple environment assets until the caller chooses one explicitly.

Example:

```python
from cinestage.director.compiler_models import AssetSnapshot

snapshot = AssetSnapshot.from_asset_bible(asset_bible)
execution = compile_director_plan(
    approved_intent,
    snapshot,
    provider_capabilities,
    compilation_request,
)
```

The projection is immutable and deterministic for a given Bible revision.
Updating an asset creates a new Bible revision and therefore a new snapshot
identity; an existing compiled plan remains pinned to its original snapshot.

## Reference image policy

An image is included in provider-facing `reference_images` only when its
`AssetReferenceImage.approved` flag is true. The reference ID is a logical
reference, not a public URL or a local filesystem path. A media repository /
signed-URL resolver must translate approved reference IDs into provider-ready
media locations at execution time. This module deliberately does not invent
URLs or expose storage paths.

## Current boundary

This connects the existing Asset Bible domain model to Director compilation.
It does not yet implement binary upload, thumbnailing, image generation,
reference-image review UI, signed URL resolution, or direct CelStudio project
asset synchronization. Those require a storage adapter and a CelStudio-side
asset mapping contract; they are separate from the immutable metadata
projection.
