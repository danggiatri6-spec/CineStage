# Character reference binding for AI video

The AI-video control manifest now has a small, deterministic character-reference
resolver. It accepts records from the project's authoritative asset catalogue
and converts them into immutable `ReferenceAsset` values carrying the actor ID,
asset ID, content SHA-256, URI, and role.

Rules:

- Missing actor assets fail closed.
- Multiple visual versions for one actor require an explicit asset selection.
- A selected asset must be bound to that exact actor.
- Duplicate asset IDs, malformed hashes, and empty URI/version metadata are rejected.
- The resolver never invents an asset URI, checksum, actor ID, or version.

This is the binding seam, not yet a complete Character Bible or asset-management
UI. A production integration must supply catalogue records from the project
asset store and preserve its approval/version semantics.
