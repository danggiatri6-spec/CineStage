# Native Director-to-Episode Import

CineStage exposes a native, AI-independent path for applying an already
approved DirectorPlan to a CelStudio Series Episode.

## Endpoint

`POST /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/director-import`

The request contains:
- `director_plan`: the frozen DirectorPlan for one shot
- `set_name`: an explicit CelStudio set/library mapping
- `character_by_actor`: explicit Director actor ID to CelStudio character ID mapping
- `projection`: calibrated world-to-stage projection (`pixels_per_meter`,
  `origin_x`, `ground_y`, `screen_right_axis`, `depth_axis`)
- `expected_revision`: the Episode script revision the user reviewed
- optional scale and expression/look timing defaults

The route requires the authenticated project's `scripts:write` scope and
project-scoped Series workspace resolution.

## Commit gates

The import is fail-closed and performs these steps:

1. Load the current Episode script and compare its revision to
   `expected_revision`.
2. Compile the DirectorPlan through the existing conservative bridge.
3. Reject the operation if any bridge finding remains unresolved. This includes
   uncalibrated 3D-to-2D projections, unmapped expressions, and unsolved
   contact/IK operations.
4. Run the native CelStudio validator against the proposed complete Episode
   script.
5. Save through the adapter's optimistic revision check.

A rejected import does not write the Episode. A stale revision returns HTTP 409;
unresolved bridge findings or native validation errors return HTTP 422. The
endpoint does not call an AI provider and does not silently approximate
unsupported interactions.

## Scope

This first increment imports one DirectorPlan shot into an existing Episode.
It does not yet parse arbitrary screenplay prose, split a scene into shots, or
invent character/set mappings. Those are separate Director planning steps;
the native import boundary accepts structured, approved intent only.
