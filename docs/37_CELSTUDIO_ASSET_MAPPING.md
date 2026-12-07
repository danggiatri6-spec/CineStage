# Asset Bible to CelStudio native asset mapping

## Boundary

Asset Bible is the canonical identity, version and reference-image registry.
CelStudio remains authoritative for editable project schema, character Puppet
rigs, scene/set JSON and inline prop definitions.

A reference image is not a CelStudio character. Character mappings require a
native character JSON containing non-empty parts and Puppet rig structures.
Set mappings must resolve to an existing JSON object referenced by the native
sets map. Props must already exist in the native inline props library.
Wardrobe and other kinds remain reference-only until their native schema
mapping is explicitly implemented.

## Read-only audit

The module cinestage.celstudio.asset_sync provides
audit_celstudio_asset_mappings(bible, project_root, script, mappings,
native_adapter=...). Each mapping explicitly pairs an Asset Bible asset_id
with a CelStudio target_id. The audit checks approved active versions, native
library membership, project-relative file containment, JSON structure and
optional native compiler diagnostics.

The audit does not write files, mutate the script, copy reference images into
CelStudio or synthesize Puppet rigs. It returns compatible mappings and
structured findings. Path traversal and symlink escapes are rejected.

This is a compatibility audit, not a bidirectional sync engine. Version pinning
and safe import/export semantics must be specified before native files are
modified.
