"""Conservative Director Plan -> CelStudio v2 screenplay bridge.

Only translates fields with explicit, calibrated mappings. Unsupported spatial or
contact semantics are surfaced as findings instead of being guessed.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
import math


@dataclass(frozen=True, slots=True)
class CelStudioProjection:
    """Explicit 2D stage calibration for a DirectorIntent world coordinate system."""
    pixels_per_meter: float
    origin_x: float
    ground_y: float
    screen_right_axis: str = "x"
    depth_axis: str = "z"

    def __post_init__(self):
        if not math.isfinite(self.pixels_per_meter) or self.pixels_per_meter <= 0:
            raise ValueError("pixels_per_meter must be positive and finite")
        if not math.isfinite(self.origin_x) or not math.isfinite(self.ground_y):
            raise ValueError("projection origins must be finite")
        if self.screen_right_axis not in ("x", "z") or self.depth_axis not in ("x", "z"):
            raise ValueError("screen_right_axis and depth_axis must be x or z")
        if self.screen_right_axis == self.depth_axis:
            raise ValueError("screen_right_axis and depth_axis must differ")

    def point(self, position: dict[str, Any]) -> tuple[float, float]:
        horizontal = float(position[self.screen_right_axis])
        vertical = float(position["y"])
        return (
            round(self.origin_x + horizontal * self.pixels_per_meter, 4),
            round(self.ground_y - vertical * self.pixels_per_meter, 4),
        )


@dataclass(frozen=True, slots=True)
class CelStudioDirectorMapping:
    set_name: str
    character_by_actor: dict[str, str]
    projection: CelStudioProjection
    default_scale: float = 1.0
    look_duration: float = 0.18
    expression_duration: float = 0.28

    def __post_init__(self):
        if not self.set_name:
            raise ValueError("set_name is required")
        if not math.isfinite(self.default_scale) or self.default_scale <= 0:
            raise ValueError("default_scale must be positive and finite")


@dataclass(frozen=True, slots=True)
class DirectorBridgeResult:
    script: dict[str, Any]
    findings: tuple[dict[str, Any], ...]


_SUPPORTED_EXPRESSIONS = {
    "neutral", "soft", "happy", "joy", "surprise", "awe", "curious",
    "worried", "oops", "smug", "focus", "still",
}


def _plain(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    return value


def _quat_yaw(rotation):
    """Return yaw around DirectorIntent +Y; CelStudio's 2D facing uses its sign."""
    x, y, z, w = (float(rotation[k]) for k in ("x", "y", "z", "w"))
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + z * z))


def _blocking_index(plan):
    return {item["actor_id"]: item for item in plan.get("blocking", [])}


def compile_director_to_celstudio_script(
    director_plan: Any,
    base_script: dict[str, Any],
    mapping: CelStudioDirectorMapping,
    *,
    native_adapter: Any | None = None,
    project_root: Any | None = None,
) -> DirectorBridgeResult:
    """Create a native CelStudio script from a compiled DirectorPlan.

    This is a pure transformation: it does not write files, call providers or
    mutate the supplied base script. Existing project assets/rigs/sets are retained.
    """
    plan = _plain(director_plan)
    if not isinstance(plan, dict) or not isinstance(base_script, dict):
        raise TypeError("director_plan and base_script must be objects")
    script = __import__("copy").deepcopy(base_script)
    findings: list[dict[str, Any]] = []

    if not isinstance(script.get("shots"), list):
        raise ValueError("base CelStudio script must contain a shots array")
    if mapping.set_name not in script.get("sets", {}):
        raise ValueError(f"CelStudio set is not present in base script: {mapping.set_name}")
    characters = script.get("characters", {})
    actors = plan.get("participants", [])
    actor_ids = [p.get("actor_id") for p in actors]
    if not actors or any(not actor_id for actor_id in actor_ids):
        raise ValueError("DirectorPlan participants must contain actor_id values")
    missing_map = [actor_id for actor_id in actor_ids if actor_id not in mapping.character_by_actor]
    if missing_map:
        raise ValueError("Missing explicit CelStudio character mapping for: " + ", ".join(missing_map))

    for actor_id in actor_ids:
        character = mapping.character_by_actor[actor_id]
        if character not in characters:
            raise ValueError(f"Mapped CelStudio character is not in base project: {character}")

    shot_id = plan.get("shot_id") or plan.get("scene_id") or "director-shot"
    if any(s.get("id") == shot_id for s in script["shots"] if isinstance(s, dict)):
        raise ValueError(f"Shot already exists in base script: {shot_id}")
    duration = float(plan["duration_seconds"])
    fps = float(plan["fps"])
    if duration <= 0 or fps <= 0:
        raise ValueError("DirectorPlan duration_seconds and fps must be positive")
    if not math.isclose(fps, round(fps), rel_tol=0.0, abs_tol=1e-9):
        findings.append({
            "code": "celstudio.fps_non_integer",
            "severity": "requires_director_review",
            "path": "fps",
            "message": "Pinned CelStudio project format requires an integer frame rate; fractional FPS cannot be imported.",
        })

    blocking = _blocking_index(plan)
    actor_specs = []
    actor_positions: dict[str, tuple[float, float, float]] = {}
    for actor_id in actor_ids:
        item = blocking.get(actor_id)
        if item is None:
            findings.append({
                "code": "celstudio.blocking_missing", "severity": "requires_director_review",
                "path": f"blocking.{actor_id}", "message": "No root transform; actor start position was not guessed."
            })
            continue
        transform = item.get("root_transform", {})
        position = transform.get("position", {})
        rotation = transform.get("rotation", {})
        if not all(k in position for k in ("x", "y", "z")) or not all(k in rotation for k in ("x", "y", "z", "w")):
            findings.append({
                "code": "celstudio.blocking_transform_invalid", "severity": "requires_director_review",
                "path": f"blocking.{actor_id}.root_transform", "message": "Expected position and normalized quaternion."
            })
            continue
        sx, sy = mapping.projection.point(position)
        yaw = _quat_yaw(rotation)
        # A 2D rig can express facing direction, not arbitrary 3D body orientation.
        forward_x = math.sin(yaw) if mapping.projection.screen_right_axis == "x" else math.cos(yaw)
        if abs(forward_x) < 0.15:
            findings.append({
                "code": "celstudio.facing_projection_ambiguous", "severity": "requires_director_review",
                "path": f"blocking.{actor_id}.root_transform.rotation",
                "message": "Forward vector is nearly perpendicular to the configured 2D screen axis; facing was left at the rig default."
            })
            facing = None
        else:
            facing = 1.0 if forward_x > 0 else -1.0
        start = {"x": sx, "y": sy, "scale": mapping.default_scale}
        if facing is not None:
            start["facing"] = facing
        actor_specs.append({
            "id": actor_id, "character": mapping.character_by_actor[actor_id], "start": start
        })
        actor_positions[actor_id] = (sx, sy, 1.0 if facing is None else facing)

        for path_index, point in enumerate(item.get("path", [])):
            t = float(point.get("time", 0))
            p = point.get("transform", {}).get("position", {})
            if not all(k in p for k in ("x", "y", "z")):
                findings.append({
                    "code": "celstudio.path_point_invalid", "severity": "requires_director_review",
                    "path": f"blocking.{actor_id}.path[{path_index}]", "message": "Path point has no complete position."
                })
                continue
            px, py = mapping.projection.point(p)
    camera = {}
    camera_intent = plan.get("camera") or {}
    shot_size = camera_intent.get("shot_size")
    if shot_size:
        target_ids = (camera_intent.get("composition") or {}).get("subject_priority") or actor_ids
        missing_targets = [actor for actor in target_ids if actor not in actor_positions]
        if missing_targets:
            findings.append({
                "code": "celstudio.camera_subject_unresolved",
                "severity": "requires_director_review",
                "path": "camera.composition.subject_priority",
                "message": "Camera framing references actors without calibrated blocking: " + ", ".join(missing_targets),
            })
        elif shot_size not in {"CU", "MCU", "MS", "WS"}:
            findings.append({
                "code": "celstudio.camera_shot_size_unsupported",
                "severity": "requires_director_review",
                "path": "camera.shot_size",
                "message": f"Unsupported native camera shot size: {shot_size}",
            })
        else:
            world = base_script.get("world") or [1280, 720]
            if not isinstance(world, (list, tuple)) or len(world) != 2:
                findings.append({
                    "code": "celstudio.camera_world_invalid",
                    "severity": "requires_director_review",
                    "path": "world",
                    "message": "Native camera framing requires a two-dimensional world size.",
                })
            else:
                points = [actor_positions[actor] for actor in target_ids]
                centers_x = [point[0] for point in points]
                centers_y = [point[1] - 170.0 * mapping.default_scale for point in points]
                actor_width = 460.0 * mapping.default_scale
                actor_height = 460.0 * mapping.default_scale
                bounds_w = max(centers_x) - min(centers_x) + actor_width
                bounds_h = actor_height
                center_x = (min(centers_x) + max(centers_x)) / 2.0
                center_y = sum(centers_y) / len(centers_y)
                height_fraction = {"CU": 0.92, "MCU": 0.72, "MS": 0.52, "WS": 0.34}[shot_size]
                width_fraction = {"CU": 0.84, "MCU": 0.84, "MS": 0.82, "WS": 0.88}[shot_size]
                zoom_h = height_fraction * float(world[1]) / max(bounds_h, 1.0)
                zoom_w = width_fraction * float(world[0]) / max(bounds_w, 1.0)
                zoom = min(zoom_h, zoom_w)
                if not math.isfinite(zoom) or zoom <= 0:
                    findings.append({
                        "code": "celstudio.camera_zoom_invalid",
                        "severity": "requires_director_review",
                        "path": "camera.shot_size",
                        "message": "Could not derive a finite native camera zoom from the declared blocking.",
                    })
                else:
                    camera = {
                        "x": [[0.0, round(center_x, 4)]],
                        "y": [[0.0, round(center_y, 4)]],
                        "zoom": [[0.0, round(max(0.25, min(3.0, zoom)), 5)]],
                    }
    shot = {
        "id": shot_id, "duration": duration, "set": mapping.set_name,
        "description": plan.get("scene_summary", "DirectorPlan generated shot"),
        "actors": actor_specs, "props": [], "actions": [], **({"camera": camera} if camera else {})
    }
    actions = shot["actions"]

    # Convert declared actor paths into native Take.to verbs.
    for actor_id, item in blocking.items():
        if actor_id not in actor_positions:
            continue
        for point in item.get("path", []):
            t = float(point.get("time", 0))
            p = point.get("transform", {}).get("position", {})
            if 0 <= t <= duration and all(k in p for k in ("x", "y", "z")):
                px, py = mapping.projection.point(p)
                actions.append({"on": actor_id, "do": "to", "t": t, "dur": 0.25, "x": px, "y": py})

    # Resolve actor-to-actor gaze through CelStudio's native Take.look_at helper.
    for performance in plan.get("performances", []):
        actor_id = performance.get("actor_id")
        if actor_id not in actor_positions:
            continue
        gaze = performance.get("gaze_target")
        if gaze and gaze.get("entity", {}).get("entity_id") in actor_positions:
            target_id = gaze["entity"]["entity_id"]
            target_x, target_y, _ = actor_positions[target_id]
            actor_x, _actor_y, facing = actor_positions[actor_id]
            actions.append({
                "on": actor_id, "do": "look_at", "t": 0.0,
                "target": [target_x, target_y], "x": actor_x, "facing": facing,
                "dur": mapping.look_duration
            })
        elif gaze:
            findings.append({
                "code": "celstudio.gaze_target_unresolved", "severity": "requires_director_review",
                "path": f"performances.{actor_id}.gaze_target",
                "message": "Only gaze targets resolving to another blocked actor are currently translated."
            })

        emotion = performance.get("emotional_state")
        if emotion:
            if emotion not in _SUPPORTED_EXPRESSIONS:
                findings.append({
                    "code": "celstudio.expression_unmapped", "severity": "requires_director_review",
                    "path": f"performances.{actor_id}.emotional_state",
                    "message": f"No approved CelStudio expression mapping for '{emotion}'."
                })
            else:
                actions.append({
                    "on": actor_id, "do": "face", "t": 0.0, "name": emotion,
                    "dur": mapping.expression_duration
                })

        for hand_name in ("left_hand", "right_hand"):
            hand = performance.get(hand_name)
            if not hand:
                continue
            side = "l" if hand_name == "left_hand" else "r"
            hand_events = hand.get("events", [])
            scheduled = []
            if hand.get("target"):
                scheduled.append({
                    "time": 0.0, "dur": mapping.expression_duration,
                    "target": hand["target"], "path": f"performances.{actor_id}.{hand_name}.target",
                })
            for event_index, event in enumerate(hand_events):
                interval = event.get("interval", {})
                scheduled.append({
                    "time": float(interval.get("start", -1)),
                    "dur": float(event.get("transition_seconds") or 0.25),
                    "target": event.get("target") or hand.get("target"),
                    "path": f"performances.{actor_id}.{hand_name}.events[{event_index}]",
                })

            for item in scheduled:
                target = item["target"]
                t, dur = item["time"], item["dur"]
                if target is None:
                    findings.append({
                        "code": "celstudio.hand_target_missing", "severity": "requires_director_review",
                        "path": item["path"], "message": "Hand event has no target."
                    })
                    continue
                if t < 0 or t > duration or dur <= 0 or t + dur > duration + 1e-6:
                    findings.append({
                        "code": "celstudio.hand_event_time_invalid", "severity": "requires_director_review",
                        "path": item["path"], "message": "Hand event time/duration is outside the shot."
                    })
                    continue
                if native_adapter is None or project_root is None:
                    findings.append({
                        "code": "celstudio.native_ik_runtime_unavailable", "severity": "requires_director_review",
                        "path": item["path"], "message": "Install the native CelStudio Stage/Puppet runtime to solve calibrated hand IK."
                    })
                    continue
                try:
                    if target.get("point") is not None and target.get("frame") == "world":
                        target_world = mapping.projection.point(target["point"])
                    elif target.get("entity", {}).get("entity_id") in actor_positions:
                        entity = target["entity"]
                        anchor_name = entity.get("anchor") or entity.get("body_part")
                        aliases = {"left_hand": "hand_l", "right_hand": "hand_r"}
                        anchor_name = aliases.get(anchor_name, anchor_name)
                        if not anchor_name:
                            raise ValueError("Entity hand target must specify an explicit CelStudio anchor/body_part")
                        target_world = native_adapter.resolve_actor_anchor(
                            project_root, script, shot_id, entity["entity_id"], anchor_name, t
                        )
                    else:
                        raise ValueError("Only world-space points and explicitly anchored blocked actors are supported")
                    channels = native_adapter.solve_hand_target(
                        project_root, script, shot_id, actor_id, target_world, t, side
                    )
                    actions.append({
                        "on": actor_id, "do": "to", "t": t, "dur": dur,
                        "ease": "inout", **channels,
                    })
                except Exception as exc:
                    findings.append({
                        "code": "celstudio.hand_ik_solve_failed", "severity": "requires_director_review",
                        "path": item["path"], "message": str(exc),
                    })

    # Solve explicitly declared two-person hand contacts atomically. Both actors
    # must reach the same midpoint; never emit a one-sided approximation.
    hand_aliases = {
        "left_hand": ("l", "hand_l"), "hand_l": ("l", "hand_l"),
        "right_hand": ("r", "hand_r"), "hand_r": ("r", "hand_r"),
    }
    for interaction in plan.get("interactions", []):
        kind = interaction.get("type")
        path = f"interactions.{interaction.get('interaction_id', 'unknown')}"
        if kind in ("touch", "hold", "support"):
            source = interaction.get("source") or {}
            target = interaction.get("target") or {}
            source_actor = source.get("entity_id")
            target_actor = target.get("entity_id")
            source_part = source.get("anchor") or source.get("body_part") or interaction.get("body_part")
            target_part = target.get("anchor") or target.get("body_part") or interaction.get("target_body_part")
            source_hand = hand_aliases.get(source_part)
            target_hand = hand_aliases.get(target_part)
            interval = interaction.get("interval") or {}
            t0, t1 = float(interval.get("start", -1)), float(interval.get("end", -1))
            if (source_actor not in actor_positions or target_actor not in actor_positions
                    or source_actor == target_actor or source_hand is None or target_hand is None):
                findings.append({
                    "code": "celstudio.contact_spec_incomplete", "severity": "requires_director_review",
                    "path": path,
                    "message": "Two distinct blocked actors and explicit left/right hand anchors are required for hand contact."
                })
                continue
            if t0 < 0 or t1 <= t0 or t1 > duration + 1e-6:
                findings.append({
                    "code": "celstudio.contact_time_invalid", "severity": "requires_director_review",
                    "path": path, "message": "Contact interval must be within the shot."
                })
                continue
            if native_adapter is None or project_root is None:
                findings.append({
                    "code": "celstudio.native_contact_runtime_unavailable", "severity": "requires_director_review",
                    "path": path, "message": "Native CelStudio Stage/Puppet runtime is required to solve paired hand contact."
                })
                continue
            try:
                source_anchor = native_adapter.resolve_actor_anchor(
                    project_root, script, shot_id, source_actor, source_hand[1], t0
                )
                target_anchor = native_adapter.resolve_actor_anchor(
                    project_root, script, shot_id, target_actor, target_hand[1], t0
                )
                contact = (
                    (float(source_anchor[0]) + float(target_anchor[0])) / 2.0,
                    (float(source_anchor[1]) + float(target_anchor[1])) / 2.0,
                )
                source_channels = native_adapter.solve_hand_target(
                    project_root, script, shot_id, source_actor, contact, t0, source_hand[0]
                )
                target_channels = native_adapter.solve_hand_target(
                    project_root, script, shot_id, target_actor, contact, t0, target_hand[0]
                )
                # Commit neither side until both IK solutions are available.
                paired_actions = [
                    {"on": source_actor, "do": "to", "t": t0, "dur": t1 - t0,
                     "ease": "inout", **source_channels},
                    {"on": target_actor, "do": "to", "t": t0, "dur": t1 - t0,
                     "ease": "inout", **target_channels},
                ]
                actions.extend(paired_actions)
            except Exception as exc:
                findings.append({
                    "code": "celstudio.contact_ik_rejected", "severity": "requires_director_review",
                    "path": path, "message": f"Paired contact rejected atomically: {exc}"
                })
        elif kind == "handoff":
            source = interaction.get("source") or {}
            target = interaction.get("target") or {}
            source_actor, target_actor = source.get("entity_id"), target.get("entity_id")
            source_hand = hand_aliases.get(source.get("anchor") or source.get("body_part") or interaction.get("body_part"))
            target_hand = hand_aliases.get(target.get("anchor") or target.get("body_part") or interaction.get("target_body_part"))
            interval = interaction.get("interval") or {}
            t0, t1 = float(interval.get("start", -1)), float(interval.get("end", -1))
            transfer_at = interaction.get("transfer_complete_at")
            prop_id = interaction.get("prop_id")
            if (not prop_id or prop_id not in script.get("props", {})
                    or source_actor not in actor_positions or target_actor not in actor_positions
                    or source_actor == target_actor or source_hand is None or target_hand is None
                    or transfer_at is None):
                findings.append({
                    "code": "celstudio.handoff_spec_incomplete", "severity": "requires_director_review",
                    "path": path,
                    "message": "Handoff requires a known prop library id, two blocked actors, explicit source/target hand anchors, and transfer_complete_at."
                })
                continue
            transfer_at = float(transfer_at)
            if t0 < 0 or transfer_at <= t0 or transfer_at > t1 or t1 > duration + 1e-6:
                findings.append({
                    "code": "celstudio.handoff_time_invalid", "severity": "requires_director_review",
                    "path": path, "message": "Handoff transfer_complete_at must fall after interval.start and no later than interval.end within the shot."
                })
                continue
            if native_adapter is None or project_root is None:
                findings.append({
                    "code": "celstudio.native_handoff_runtime_unavailable", "severity": "requires_director_review",
                    "path": path, "message": "Native CelStudio Stage/Puppet runtime is required to solve the paired handoff."
                })
                continue
            try:
                source_anchor = native_adapter.resolve_actor_anchor(
                    project_root, script, shot_id, source_actor, source_hand[1], t0
                )
                target_anchor = native_adapter.resolve_actor_anchor(
                    project_root, script, shot_id, target_actor, target_hand[1], t0
                )
                contact = (
                    (float(source_anchor[0]) + float(target_anchor[0])) / 2.0,
                    (float(source_anchor[1]) + float(target_anchor[1])) / 2.0,
                )
                source_channels = native_adapter.solve_hand_target(
                    project_root, script, shot_id, source_actor, contact, t0, source_hand[0]
                )
                target_channels = native_adapter.solve_hand_target(
                    project_root, script, shot_id, target_actor, contact, t0, target_hand[0]
                )
                # Both hands reach the same point before ownership switches.
                actions.extend([
                    {"on": source_actor, "do": "to", "t": t0, "dur": transfer_at - t0,
                     "ease": "inout", **source_channels},
                    {"on": target_actor, "do": "to", "t": t0, "dur": transfer_at - t0,
                     "ease": "inout", **target_channels},
                ])
                # CelStudio renders props from a static anchor plus its native
                # attach channel. Two mutually exclusive instances let ownership
                # switch at one exact timeline boundary without inventing parenting.
                source_instance = f"{prop_id}__handoff_from__{interaction.get('interaction_id', 'event')}"
                target_instance = f"{prop_id}__handoff_to__{interaction.get('interaction_id', 'event')}"
                shot["props"].extend([
                    {"id": source_instance, "prop": prop_id, "spec": {
                        "anchor": {"actor": source_actor, "point": source_hand[1]},
                        "channels": {
                            "attach": [[0.0, 1.0, "linear"]],
                            "opacity": [[0.0, 1.0, "step"], [transfer_at, 0.0, "step"]],
                        },
                    }},
                    {"id": target_instance, "prop": prop_id, "spec": {
                        "anchor": {"actor": target_actor, "point": target_hand[1]},
                        "channels": {
                            "attach": [[0.0, 1.0, "linear"]],
                            "opacity": [[0.0, 0.0, "step"], [transfer_at, 1.0, "step"]],
                        },
                    }},
                ])
            except Exception as exc:
                findings.append({
                    "code": "celstudio.handoff_ik_rejected", "severity": "requires_director_review",
                    "path": path, "message": f"Prop handoff rejected atomically: {exc}"
                })
        elif kind in ("embrace", "push", "pull", "reach_toward"):
            findings.append({
                "code": "celstudio.contact_solver_required", "severity": "requires_director_review",
                "path": path,
                "message": f"Interaction '{kind}' requires a dedicated calibrated solver; no fake contact animation was generated."
            })

    # Optional DirectorIntent prop-state timeline. Each ownership segment is
    # represented by a native prop instance attached to one explicit Puppet
    # hand anchor; unassigned/in-transit events close the previous segment.
    handoff_prop_ids = {
        item.get("prop_id") for item in plan.get("interactions", [])
        if item.get("type") == "handoff" and item.get("prop_id")
    }
    prop_events_by_id: dict[str, list[dict[str, Any]]] = {}
    for event in plan.get("prop_state_events", []):
        prop_events_by_id.setdefault(event.get("prop_id"), []).append(event)
    for prop_id, events in prop_events_by_id.items():
        if prop_id in handoff_prop_ids:
            continue  # The handoff interaction owns this prop's transfer track.
        if prop_id not in script.get("props", {}):
            findings.append({
                "code": "celstudio.prop_asset_unmapped", "severity": "requires_director_review",
                "path": f"prop_state_events.{prop_id}",
                "message": "Prop state references no existing CelStudio prop-library asset."
            })
            continue
        ordered = sorted(events, key=lambda item: float(item.get("time", -1)))
        times = [float(item.get("time", -1)) for item in ordered]
        if any(t < 0 or t > duration for t in times) or len(times) != len(set(times)):
            findings.append({
                "code": "celstudio.prop_state_timeline_invalid", "severity": "requires_director_review",
                "path": f"prop_state_events.{prop_id}",
                "message": "Prop state times must be unique and within the shot."
            })
            continue
        for index, event in enumerate(ordered):
            state = event.get("state")
            if state not in ("owned_by_actor", "supported_by_actor"):
                if state == "placed_at":
                    findings.append({
                        "code": "celstudio.prop_surface_anchor_unsupported", "severity": "requires_director_review",
                        "path": f"prop_state_events.{event.get('event_id', index)}",
                        "message": "Surface placement needs an explicit mapped CelStudio scene anchor; no location was guessed."
                    })
                continue
            actor_id = event.get("actor_id")
            hand_value = event.get("hand")
            hand_part = event.get("body_part")
            side = hand_aliases.get(hand_part) if hand_part else (
                {"left": ("l", "hand_l"), "right": ("r", "hand_r")}.get(hand_value)
            )
            if actor_id not in actor_positions or side is None:
                findings.append({
                    "code": "celstudio.prop_owner_anchor_incomplete", "severity": "requires_director_review",
                    "path": f"prop_state_events.{event.get('event_id', index)}",
                    "message": "Prop ownership requires a blocked actor and one explicit left/right hand anchor; two-hand grip is not yet supported."
                })
                continue
            start = float(event.get("time", 0))
            end = times[index + 1] if index + 1 < len(times) else duration
            if end <= start:
                continue
            instance_id = f"{prop_id}__state__{event.get('event_id', index)}"
            opacity_keys = [[0.0, 0.0, "step"]] if start > 0 else []
            opacity_keys.append([start, 1.0, "step"])
            if end < duration:
                opacity_keys.append([end, 0.0, "step"])
            shot["props"].append({
                "id": instance_id, "prop": prop_id, "spec": {
                    "anchor": {"actor": actor_id, "point": side[1]},
                    "channels": {
                        "attach": [[0.0, 1.0, "linear"]],
                        "opacity": opacity_keys,
                    },
                },
            })

    script["shots"].append(shot)
    script["fps"] = int(round(fps)) if math.isclose(fps, round(fps), rel_tol=0.0, abs_tol=1e-9) else fps
    return DirectorBridgeResult(script=script, findings=tuple(findings))


class DirectorEpisodeImportRejected(ValueError):
    """A Director plan could not be safely committed to a native Episode."""


def import_director_plan_into_episode(
    director_plan: Any,
    adapter: Any,
    series_root: Any,
    episode_id: str,
    mapping: CelStudioDirectorMapping,
    *,
    expected_revision: int,
) -> dict[str, Any]:
    """Compile, validate and revision-safely save one Director shot into an Episode.

    The operation is deliberately fail-closed: unresolved bridge findings or native
    CelStudio compiler diagnostics prevent any write. The adapter's optimistic
    revision check is the final concurrency guard.
    """
    if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
        raise ValueError("expected_revision must be a non-negative integer")
    loaded = adapter.load_episode(series_root, episode_id)
    if loaded.get("revision") != expected_revision:
        raise DirectorEpisodeImportRejected(
            f"Episode revision conflict: expected {expected_revision}, current {loaded.get('revision')}"
        )
    result = compile_director_to_celstudio_script(
        director_plan, loaded["script"], mapping,
        native_adapter=adapter, project_root=loaded["root"],
    )
    if result.findings:
        raise DirectorEpisodeImportRejected({
            "reason": "director bridge requires review",
            "findings": list(result.findings),
        })
    diagnostics = adapter.validate(loaded["root"], result.script)
    if diagnostics:
        raise DirectorEpisodeImportRejected({
            "reason": "native CelStudio validation failed",
            "native_validation": diagnostics,
        })
    saved = adapter.save_episode(
        series_root, episode_id, result.script, expected_revision=expected_revision,
    )
    return {
        "script": saved.script,
        "revision": saved.revision,
        "shot_id": result.script["shots"][-1]["id"],
        "saved": True,
        "findings": [],
        "native_validation": [],
    }



def import_director_sequence_into_episode(
    director_plans: list[dict[str, Any]],
    approved_shot_ids: list[str],
    adapter: Any,
    series_root: Any,
    episode_id: str,
    mapping: CelStudioDirectorMapping,
    *,
    expected_revision: int,
) -> dict[str, Any]:
    """Atomically compile and save an explicitly approved multi-shot sequence."""
    if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
        raise ValueError("expected_revision must be a non-negative integer")
    if not isinstance(director_plans, list) or not director_plans or len(director_plans) > 500:
        raise ValueError("director_plans must contain between 1 and 500 plans")
    if not isinstance(approved_shot_ids, list) or any(not isinstance(item, str) or not item for item in approved_shot_ids):
        raise ValueError("approved_shot_ids must be a list of non-empty shot IDs")
    shot_ids = [plan.get("shot_id") for plan in director_plans if isinstance(plan, dict)]
    if len(shot_ids) != len(director_plans) or any(not item for item in shot_ids) or len(set(shot_ids)) != len(shot_ids):
        raise DirectorEpisodeImportRejected("Sequence contains invalid or duplicate shot IDs")
    if set(approved_shot_ids) != set(shot_ids) or len(approved_shot_ids) != len(shot_ids):
        raise DirectorEpisodeImportRejected("Every sequence shot must be explicitly approved exactly once")
    loaded = adapter.load_episode(series_root, episode_id)
    if loaded.get("revision") != expected_revision:
        raise DirectorEpisodeImportRejected(
            f"Episode revision conflict: expected {expected_revision}, current {loaded.get('revision')}"
        )
    script = loaded["script"]
    for plan in director_plans:
        result = compile_director_to_celstudio_script(
            plan, script, mapping, native_adapter=adapter, project_root=loaded["root"],
        )
        if result.findings:
            raise DirectorEpisodeImportRejected({
                "reason": "director sequence bridge requires review",
                "shot_id": plan["shot_id"],
                "findings": list(result.findings),
            })
        script = result.script
    diagnostics = adapter.validate(loaded["root"], script)
    if diagnostics:
        raise DirectorEpisodeImportRejected({
            "reason": "native CelStudio validation failed",
            "native_validation": diagnostics,
        })
    saved = adapter.save_episode(
        series_root, episode_id, script, expected_revision=expected_revision,
    )
    return {
        "script": saved.script,
        "revision": saved.revision,
        "shot_ids": shot_ids,
        "saved": True,
        "findings": [],
        "native_validation": [],
    }
