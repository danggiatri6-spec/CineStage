# Director Plan to CelStudio v2 Bridge

CineStage now has a conservative, pure bridge from a compiled DirectorPlan to
a native CelStudio v2 screenplay script.

## Preview endpoint

`POST /api/v1/celstudio/projects/{project_id}/director-preview`

The request supplies:
- a compiled DirectorPlan,
- an explicit mapping from DirectorIntent actor IDs to CelStudio character IDs,
- an explicit CelStudio set name,
- a calibrated 2D projection (pixels per meter, stage origin and selected
  world horizontal axis).

The response contains a modified script and structured findings. It is a
preview only (`saved: false`); it does not overwrite the project or submit an
AI generation job.

## Currently translated

- Participant IDs become native CelStudio shot actor IDs.
- Explicitly mapped character IDs are checked against the project's character
  library.
- Blocking root positions become native actor start channels `x` and `y`.
- Projected yaw becomes CelStudio's 2D `facing` channel when unambiguous.
- Blocking path positions become native `Take.to` actions.
- Actor-to-actor gaze becomes native `Take.look_at` actions.
- Approved CelStudio expression names become native `Take.face` actions.

The bridge preserves the project's existing assets, character library, sets,
props and existing shots. Duplicate shot IDs and missing asset/set mappings
are rejected.

## Deliberate non-guesses

DirectorIntent uses 3D world coordinates while CelStudio is a 2D stage. The
bridge therefore requires a caller-supplied projection calibration; it does
not assume that world units equal pixels or that a particular axis is the
camera's screen-right axis.

Hand IK targets, touch/embrace/push/pull, prop handoffs, arbitrary quaternion
body orientation, camera transforms and unresolved world/camera/anchor gaze
targets are not converted into fake rig channels. They are retained in the
DirectorPlan and surfaced as `requires_director_review` findings until a
calibrated contact/IK solver and asset-specific rig mapping are implemented.

## Verification boundary

Unit tests cover deterministic script generation, mutual actor gaze,
expression verbs, explicit character/set mapping, non-mutation of the base
script, and the preview HTTP route. These tests do not replace validation and
rendering against a real CelStudio project with production character rigs.
