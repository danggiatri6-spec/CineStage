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

- Manifest creation and verification are read-only with respect to CelStudio.
- Native content drift, Asset Bible version drift, approval revocation, identity
  mismatch and unpinned Director targets are blocking findings.
- This is a one-way identity/version binding, not an automatic importer/exporter.
- The manifest does not synthesize Puppet rigs from reference images.
- Wardrobe and other unsupported Asset Bible kinds remain reference-only.
- Filesystem hashing assumes the configured CelStudio project is trusted and
  locally accessible to the API process.
- The caller must rebuild and explicitly adopt a new manifest after an approved
  Asset Bible version or native CelStudio asset changes.
