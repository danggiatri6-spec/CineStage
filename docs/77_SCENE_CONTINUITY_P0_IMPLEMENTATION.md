# Scene Continuity P0 — Backend Contract and Implementation Notes

Status: initial domain contract implemented on `work/template-workflow-intelligence`.
This is not yet a connected upload API, screenplay resolver, UI gate, database migration,
or generation-worker enforcement.

## Implemented domain objects

- `SceneEntity`: stable project-level `scene_id`, canonical name, aliases, reference status,
  and active version pointer. Names and aliases are descriptive only, never identity keys.
- `SceneVersion`: immutable-version contract, version number, approved master reference ID,
  identity anchors, fixed/variable elements, change reason and approval state.
- `SceneReferenceAsset`: asset ID, scene/version binding, role, content URI, SHA-256,
  origin, approval, viewpoint, locked/uncertain facts and derivation links.
- `ScenePackage`: aggregate validation ensuring versions and assets belong to one scene,
  IDs are unique, and the active version exists and is approved.
- `ShotSceneBinding`: explicit shot-to-scene/version/state binding and selected reference IDs.
- `preflight_scene_binding`: deterministic readiness check. It blocks wrong-scene/version
  references, missing/unapproved master images, unapproved selected references, and
  scene-status mismatches. Historical non-active versions are allowed with a warning.

## Safety and authority rules

1. A scene with status `reference_required`, `draft`, or `needs_review` cannot pass formal
   generation preflight.
2. A master image must exist, be approved, and belong to the exact bound scene version.
3. Every selected reference must be approved and belong to the exact same scene/version.
4. Two scenes with identical names remain distinct unless an explicit scene-resolution
   operation links them. This module does not perform fuzzy name matching.
5. Generated candidates default to `pending`; this module never approves them.
6. The contract stores hashes and URIs but does not upload files or verify the bytes behind
   a URI. The media service must calculate SHA-256 at ingestion and enforce immutability.
7. A story-state change (night, rain, destruction) must be represented by a new version or
   explicit state object in the next implementation stage; it must not overwrite an old
   approved reference or historical take.

## Remaining P0 integration work

- Persistent repository/schema and migration for scenes, versions, references and bindings.
- Upload/select API backed by the existing content-addressed media store.
- Screenplay scene detection and creator-confirmed entity resolution.
- Scene list and mandatory new-scene reference submission UI.
- Generation worker must call this preflight before provider submission; API-only validation
  is insufficient because workers can be invoked independently.
- ShotTake must snapshot scene/version/reference IDs and hashes.
- PC filesystem and cloud object-store adapters must expose identical logical asset IDs.

## Acceptance tests in this change

- Approved master + same-version approved references pass.
- New/unapproved scene fails.
- Pending selected reference fails.
- Cross-scene reference fails.
- Missing master fails.
- Duplicate asset IDs fail.
- Same display name does not collapse separate scene identities.
