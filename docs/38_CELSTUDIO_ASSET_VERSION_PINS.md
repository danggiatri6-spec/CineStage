# Immutable Asset Bible ↔ CelStudio version pins

## Purpose

The Asset Bible remains the canonical identity/version registry. CelStudio
remains authoritative for its native editable character Puppet rigs, set JSON
and inline prop definitions. The manifest binds these two systems without
pretending that a reference image is a native CelStudio asset.

## Manifest contract

`cinestage.celstudio.asset_manifest` provides:

- `build_celstudio_asset_manifest(...)`: first runs the existing native
  compatibility audit, then records each approved active Asset Bible
  `asset_version_id`, asset kind, explicit CelStudio target ID, native path
  (for characters/sets), and SHA-256 of the native content.
- `CelStudioAssetManifest.to_dict()/from_dict()`: stable JSON-compatible
  serialization for storage in a project manifest.
- `verify_celstudio_asset_manifest(...)`: checks project/Bible identity,
  active Asset Bible version, asset kind, native path and native content hash.

Character and set hashes cover the exact bytes of their native JSON files.
Inline prop hashes cover canonical UTF-8 JSON (sorted keys, compact separators).
The manifest captures the Asset Bible revision for traceability; verification
pins each mapped asset's active version rather than invalidating every pin
when an unrelated Bible asset changes.

## Safety properties

- Explicit mappings only; no name matching or guessed target IDs.
- Manifest creation fails if any requested mapping fails the native audit.
- Verification is read-only and never repairs or overwrites CelStudio assets.
- A changed active Asset Bible version or changed native content produces a
  blocking structured finding.
- Reference images do not replace Puppet rigs. Wardrobe/other assets remain
  reference-only until a native schema adapter exists.

## Current boundary

This is version pinning and drift detection, not automatic import/export,
bidirectional synchronization, a transactional multi-file update, or a UI
workflow. Persist the manifest alongside the CineStage project using a
project-scoped repository and require successful verification before native
stage preview or generation. The existing local JSON Asset Bible repository
remains single-process development storage; production multi-worker use needs
a transactional repository.


## Authenticated API

The CelStudio project router exposes two optional integration endpoints:

- `POST /api/v1/celstudio/projects/{project_id}/asset-manifest`
  accepts `bible_id` and explicit `[{asset_id,target_id}]` mappings, then
  returns a portable manifest. It does not persist or modify either asset
  system.
- `POST /api/v1/celstudio/projects/{project_id}/asset-manifest/verify`
  accepts `bible_id` and a submitted manifest, then checks pins and native
  CelStudio compiler diagnostics.

Both endpoints require the configured trusted execution authenticator,
`assets:read`, and exact equality between the authenticated project ID and
the configured CelStudio project ID. The Asset Bible is loaded from the
tenant/project-scoped repository; request bodies cannot provide filesystem
paths. Missing repository/runtime configuration fails closed.


## Verified Director preview gate

`POST /api/v1/celstudio/projects/{project_id}/director-preview-verified`
accepts the normal Director preview payload plus `bible_id` and
`asset_manifest`. It requires the same trusted authentication and
`assets:read` project scope as the manifest endpoints. It verifies Asset
Bible pins and native CelStudio compiler diagnostics before compiling the
Director preview. Any drift or native project diagnostic blocks preview and
returns structured findings; it never saves the script. The original
`director-preview` route remains available for compatibility and does not
claim to enforce manifest pins.
