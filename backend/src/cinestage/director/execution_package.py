"""Attach canonical shot-control manifests to compiled execution routes.

This is a pure packaging step: it never calls a vendor or creates a job. The
result remains compatible with the receipt-based ExecutionService contract.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from cinestage.execution.control_manifest import ShotControlManifest


class ShotPackageError(ValueError):
    """Shot controls cannot be safely attached to the compiled route."""


def attach_shot_manifests(
    execution_plan: Mapping[str, Any],
    manifests: Sequence[ShotControlManifest | Mapping[str, Any]],
    *,
    route: str = "video",
) -> dict[str, Any]:
    """Return a copied execution plan with validated manifests inside its route package.

    Manifest order is canonical timeline order. Their summed duration must match
    the compiled route duration; all shots must belong to one project/episode.
    """
    if not isinstance(execution_plan, Mapping):
        raise ShotPackageError("execution_plan must be an object")
    if not isinstance(manifests, (tuple, list)) or not manifests:
        raise ShotPackageError("at least one shot manifest is required")
    parsed = []
    for raw in manifests:
        try:
            parsed.append(raw if isinstance(raw, ShotControlManifest)
                          else ShotControlManifest.model_validate(raw))
        except (ValidationError, TypeError) as exc:
            raise ShotPackageError(f"invalid shot manifest: {exc}") from exc
    shot_ids = [item.shot_id for item in parsed]
    if len(shot_ids) != len(set(shot_ids)):
        raise ShotPackageError("shot manifest IDs must be unique")
    project_ids = {item.project_id for item in parsed}
    episode_ids = {item.episode_id for item in parsed}
    if len(project_ids) != 1 or len(episode_ids) != 1:
        raise ShotPackageError("all shot manifests must belong to one project and episode")
    routes = execution_plan.get("routes")
    if not isinstance(routes, (tuple, list)):
        raise ShotPackageError("execution_plan.routes must be a list")
    result = dict(execution_plan)
    copied_routes = [dict(item) if isinstance(item, Mapping) else item for item in routes]
    selected = [item for item in copied_routes
                if isinstance(item, dict) and item.get("route") == route]
    if len(selected) != 1:
        raise ShotPackageError(f"execution plan must contain exactly one {route!r} route")
    route_plan = selected[0]
    if not route_plan.get("enabled") or not isinstance(route_plan.get("prompt_package"), Mapping):
        raise ShotPackageError(f"{route!r} route is not enabled with a prompt package")
    package = dict(route_plan["prompt_package"])
    if route != "video" or package.get("route") != "video":
        raise ShotPackageError("shot control manifests can only be attached to a video route")
    parameters = package.get("task_parameters") or {}
    duration = parameters.get("duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
        raise ShotPackageError("compiled video package must declare duration_seconds")
    manifest_duration = sum(item.duration_seconds for item in parsed)
    tolerance = max(1e-6, 0.5 / float(parameters.get("fps") or 24))
    if abs(manifest_duration - float(duration)) > tolerance:
        raise ShotPackageError("shot manifest durations do not cover the compiled video duration")
    package["shot_control_manifests"] = [
        item.model_dump(mode="json") for item in parsed
    ]
    route_plan["prompt_package"] = package
    result["routes"] = copied_routes
    return result
