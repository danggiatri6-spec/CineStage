# CelStudio Asset Manifest and Director Pin Enforcement

## Purpose

The Asset Bible remains the canonical source for asset identity, approved version
and reference-image state. CelStudio remains the source of truth for native
character Puppet rigs, set JSON and inline prop definitions.

The manifest binds an Asset Bible asset/version to an existing CelStudio native
target. It records the native target kind, project-relative path where applicable,
and SHA-256 digest of the native content. It also fingerprints the CelStudio character, set and prop indexes so remapped IDs and library entries cannot silently drift. The manifest captures the exact Asset Bible revision; even a later unrelated Bible edit requires an explicit manifest rebuild. Character and environment file digests
are calculated from their exact stored bytes; inline prop definitions are hashed
from canonical JSON.

## Build and verify

Authenticated endpoints:

- `POST /api/v1/celstudio/projects/{project_id}/asset-manifest`
  accepts a Bible ID and explicit `asset_id` / `target_id` mappings.
- `POST /api/v1/celstudio/projects/{project_id}/asset-manifest/verify`
  checks the submitted manifest against the currently authorized Bible and
  trusted CelStudio project files, then re-runs native compatibility checks so
  a fabricated or stale pin cannot bypass Puppet Rig validation.

The server derives tenant and project identity from the authenticated execution
principal. Client-supplied filesystem paths are never accepted. Only approved
active Asset Bible versions and compatible native CelStudio targets can be
pinned. Character targets must contain native parts and Puppet rig structures;
reference images alone are not character rigs.

## Durable manifest revisions

The manifest can now be persisted independently of the request payload:

- POST /api/v1/celstudio/projects/{project_id}/asset-manifest/save accepts bible_id, a manifest, and expected_revision. The server re-verifies the manifest against the current Asset Bible and native CelStudio project before writing. The first repository revision uses expected_revision: 0; each successful save increments it exactly once.
- GET /api/v1/celstudio/projects/{project_id}/asset-manifest returns the current revision. Supplying ?revision=N retrieves that immutable historical revision.

Persistence is scoped by authenticated tenant, project and configured CelStudio project ID. Storage paths are derived from hashes, not request input. Writes use atomic replacement and optimistic concurrency; stale writes return HTTP 409. Historical records are append-only and can be inspected for rollback or comparison, but rollback is an explicit new save after verification rather than mutation of old history.

The local JSON repository is a development/single-node adapter. Its lock is process-local; multi-worker or multi-node production deployments must provide a transactional implementation of CelStudioAssetManifestRepository.

## Execution snapshot binding

Execution authorization and job creation accept an optional `asset_manifest_revision`.
When supplied, the API loads that exact persisted revision under the authenticated
tenant/project scope and injects its immutable manifest plus repository revision
into the execution plan before computing the authorization hash. The create-job
request must name the same revision, so a different manifest cannot be substituted
between approval and submission. The resulting job stores the pin in
`input_snapshot.celstudio_asset_manifest`; later manifest edits do not rewrite
queued or running jobs. This is an explicit opt-in until a project has adopted a
persisted manifest. The caller must include `assets:read` in addition to
`execution:create`.

## Director preview enforcement

`POST /api/v1/celstudio/projects/{project_id}/director-preview-verified`
first verifies all manifest pins and native compiler diagnostics. It then
requires the selected Director set and every actor-to-character target to appear
in the manifest as pinned native targets. An unpinned set or character blocks
preview before Director compilation. This closes a consistency gap where a
valid manifest could previously coexist with an unrelated character/set choice
in the preview request.

The endpoint remains preview-only: it returns `saved: false` and never writes
the generated screenplay. The ordinary unverified preview route remains
available for deliberate manual workflows, but it does not provide Asset Bible
pin guarantees.

## Safety and limitations

- Manifest creation, verification and persistence are read-only with respect to CelStudio source files.
- Native content drift, Asset Bible version drift, approval revocation, identity
  mismatch and unpinned Director targets are blocking findings.
- This is a one-way identity/version binding, not an automatic importer/exporter.
- The manifest does not synthesize Puppet rigs from reference images.
- Wardrobe and other unsupported Asset Bible kinds remain reference-only.
- Filesystem hashing assumes the configured CelStudio project is trusted and
  locally accessible to the API process.
- The caller must rebuild and explicitly adopt a new manifest after an approved
  Asset Bible version or native CelStudio asset changes.


## Verified Director preview and generation-route consistency

The verified Director preview no longer accepts a client-authored manifest
object. It requires `asset_manifest_revision` and loads that immutable revision
from the server-side repository using the authenticated tenant, project and
CelStudio project scope. The supplied `bible_id` must match the stored manifest.

When an execution request opts into a manifest revision, the API also checks
every compiled generation route that contains a prompt package. Its
`asset_snapshot_id` must equal `{bible_id}:r{bible_revision}`, and its snapshot
version must equal the pinned Bible revision. Character, environment and prop
bindings in the package must each resolve to a manifest pin with the same asset
ID, version ID and kind. This check covers keyframe and video routes in a
hybrid plan, preventing the two routes from silently using different asset
versions.

Manifest pinning remains optional at execution time. A keyframe-only request
can use the keyframe route, and a video-only request can use the video route,
without requiring the other route or an adopted CelStudio manifest. If a
manifest is supplied, all included generation routes must match it.
