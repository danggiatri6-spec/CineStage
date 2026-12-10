# AI Video Control Manifest

CineStage now has a vendor-neutral typed manifest for a shot's creative intent: immutable character/scene/wardrobe/prop references, camera intent, motion intent, duration, continuity group, and required controls.

A provider adapter must compare `required_controls` with its declared capabilities before submission. Unsupported required inputs must fail with a typed capability error; optional unsupported controls must be reported as omitted, never silently treated as supported. The schema does not imply that any particular video model accepts reference images, motion video, first/last frames, depth, pose, or camera controls.

Reference URIs are identifiers, not permission to fetch arbitrary URLs. Adapters must resolve them through CineStage's tenant-scoped asset service and verify hashes before upload.
