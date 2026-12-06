"""Cross-shot continuity checks for ordered DirectorIntent revisions.

The caller supplies shots in editorial order. This module validates only facts
represented in the DirectorIntent contract and never guesses missing state.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class ContinuityFinding:
    code: str
    severity: str
    shot_id: str
    previous_shot_id: str | None
    path: str
    message: str


def _plain(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if not isinstance(value, dict):
        raise TypeError("each shot must be a DirectorIntent object or dict")
    return value


def _shot_id(shot: dict[str, Any], index: int) -> str:
    return str(shot.get("shot_id") or f"shot[{index}]")


def _character_versions(shot: dict[str, Any]) -> dict[str, str]:
    versions = {
        item["actor_id"]: item["character_version_id"]
        for item in shot.get("participants", [])
        if item.get("actor_id") and item.get("character_version_id")
    }
    for item in shot.get("blocking", []):
        actor, version = item.get("actor_id"), item.get("character_version_id")
        if actor and version:
            versions.setdefault(actor, version)
            if versions[actor] != version:
                versions[actor] = f"{versions[actor]}!conflict!{version}"
    return versions


def _prop_states(shot: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for event in shot.get("prop_state_events", []):
        prop_id = event.get("prop_id")
        if prop_id:
            result.setdefault(prop_id, []).append(event)
    for events in result.values():
        events.sort(key=lambda event: float(event.get("time", 0)))
    return result


def _state_signature(event: dict[str, Any]) -> tuple[Any, ...]:
    state = event.get("state")
    if state in ("owned_by_actor", "supported_by_actor"):
        return state, event.get("actor_id"), event.get("hand"), event.get("body_part")
    if state == "placed_at":
        return state, event.get("anchor_id")
    if state == "in_transit":
        return state, event.get("from_actor_id"), event.get("to_actor_id")
    return (state,)


def validate_film_continuity(shots: Iterable[Any]) -> list[ContinuityFinding]:
    """Validate character identity, prop ownership and camera-axis continuity.

    Input order is authoritative. Pass one scene/sequence at a time; ordering
    is never inferred from IDs, timestamps, or filenames.
    """
    ordered = [_plain(item) for item in shots]
    findings: list[ContinuityFinding] = []
    for index, current in enumerate(ordered):
        current_id = _shot_id(current, index)
        previous = ordered[index - 1] if index else None
        previous_id = _shot_id(previous, index - 1) if previous is not None else None
        current_versions = _character_versions(current)
        for actor_id, version in current_versions.items():
            if "!conflict!" in version:
                findings.append(ContinuityFinding(
                    "continuity.character_version_conflict", "error", current_id, previous_id,
                    f"blocking.{actor_id}.character_version_id",
                    f"Actor {actor_id!r} has conflicting participant and blocking character versions in this shot.",
                ))
        if previous is None:
            continue
        previous_versions = _character_versions(previous)
        for actor_id in sorted(previous_versions.keys() & current_versions.keys()):
            old, new = previous_versions[actor_id], current_versions[actor_id]
            if old != new:
                findings.append(ContinuityFinding(
                    "continuity.character_asset_changed", "error", current_id, previous_id,
                    f"participants.{actor_id}.character_version_id",
                    f"Actor {actor_id!r} changes character asset version from {old!r} to {new!r} across adjacent shots.",
                ))
        previous_scene, current_scene = previous.get("scene_id"), current.get("scene_id")
        previous_camera, current_camera = previous.get("camera") or {}, current.get("camera") or {}
        old_axis, new_axis = previous_camera.get("axis_id"), current_camera.get("axis_id")
        old_side, new_side = previous_camera.get("axis_side"), current_camera.get("axis_side")
        if (previous_scene == current_scene and old_axis and old_axis == new_axis
                and old_side in ("A", "B") and new_side in ("A", "B") and old_side != new_side):
            findings.append(ContinuityFinding(
                "continuity.camera_axis_crossing", "warning", current_id, previous_id, "camera.axis_side",
                f"Camera crosses declared axis {old_axis!r} between adjacent shots; confirm an intentional crossing or neutral reset.",
            ))
        old_props, new_props = _prop_states(previous), _prop_states(current)
        for prop_id in sorted(old_props):
            old_events = old_props[prop_id]
            new_events = new_props.get(prop_id, [])
            if not old_events:
                continue
            if not new_events or float(new_events[0].get("time", -1)) != 0:
                findings.append(ContinuityFinding(
                    "continuity.prop_initial_state_missing", "warning", current_id, previous_id,
                    f"prop_state_events.{prop_id}",
                    f"Prop {prop_id!r} has no explicit state at t=0 in the next shot; declare its carried state or an explicit unassigned/placed state.",
                ))
                continue
            old_state, new_state = _state_signature(old_events[-1]), _state_signature(new_events[0])
            # An explicit unassigned/placed_at state is a valid declaration that
            # the prop is no longer being carried into this shot. It must not be
            # mistaken for an accidental ownership discontinuity.
            declared_release = new_state[0] in ("unassigned", "placed_at")
            if old_state != new_state and not declared_release:
                findings.append(ContinuityFinding(
                    "continuity.prop_state_discontinuity", "error", current_id, previous_id,
                    f"prop_state_events.{prop_id}",
                    f"Prop {prop_id!r} ends the previous shot as {old_state!r} but starts this shot as {new_state!r}.",
                ))
    return findings
