# 12 · Data Model

## Core entities
Project, ProjectRevision, Sequence, Scene, SceneBeat, Shot, ShotDirection, Character, CharacterVersion, Location, LocationVersion, Prop, PropVersion, Wardrobe, AssetReference, Keyframe, Generation, Take, Job, Provider, ModelCapabilitySnapshot, Approval, ContinuityFinding, Timeline, Track, Clip, Export and ConsentRecord.

## Identity and versioning
Use stable UUIDs for entities. Versioned assets and creative artifacts are immutable. Mutable pointers such as latest-approved-version are explicit references, never implicit file replacement.

## Generation provenance
Every generation records:
- request ID and idempotency key;
- project/scene/shot IDs;
- provider, model and model version;
- prompt package and structured direction snapshot;
- exact asset-version IDs and reference hashes;
- parameters, seed if available, requested and actual duration/resolution;
- submitted/started/completed timestamps;
- estimated and actual cost/currency;
- provider job ID, output artifact IDs and error details;
- approval/review state and user consent reference.

## Storage
Relational database for metadata and state; file/object store for media. Store relative managed paths or object keys, content hash, MIME type, dimensions, duration and media probe output. Avoid absolute paths in portable project interchange.

## Migrations
Use numbered, reversible where practical migrations. Back up before destructive schema changes. Tests must cover migration from the previous supported schema.
