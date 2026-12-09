"""Deterministic scene coverage expansion into a frame-accurate shot sequence."""
from __future__ import annotations
import copy
import hashlib
import math
from typing import Any

class SceneCoverageError(ValueError):
    """The requested coverage cannot be represented without guessing."""

_ROLE_WEIGHT = {"speaker_close_up": 0.55, "listener_reaction": 0.25, "two_shot": 0.20, "action_master": 1.0}

def _stable_shot_id(source_shot_id: str, role: str) -> str:
    digest = hashlib.sha256(f"{source_shot_id}|{role}".encode("utf-8")).hexdigest()[:12]
    return f"coverage-{digest}"

def _allocate_frames(total_frames: int, roles: list[str]) -> list[int]:
    if total_frames < len(roles):
        raise SceneCoverageError(
            f"Beat has {total_frames} frames but {len(roles)} selected coverage shots; "
            "select fewer shots or increase the beat duration"
        )
    weights = [_ROLE_WEIGHT[role] for role in roles]
    remaining = total_frames - len(roles)
    exact = [remaining * weight / sum(weights) for weight in weights]
    allocations = [1 + math.floor(value) for value in exact]
    left = total_frames - sum(allocations)
    order = sorted(range(len(roles)), key=lambda i: (exact[i] - math.floor(exact[i]), -i), reverse=True)
    for index in order[:left]:
        allocations[index] += 1
    return allocations

def build_scene_coverage(screenplay_plan: dict[str, Any], *, selections: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Expand beat plans into an ordered, frame-accurate multi-shot sequence."""
    if not isinstance(screenplay_plan, dict) or not isinstance(screenplay_plan.get("plans"), list):
        raise SceneCoverageError("screenplay_plan.plans must be an array")
    fps = screenplay_plan["plans"][0].get("fps", 24.0) if screenplay_plan["plans"] else 24.0
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0 or fps > 120:
        raise SceneCoverageError("fps must be in (0, 120]")
    if selections is not None and not isinstance(selections, dict):
        raise SceneCoverageError("selections must map source shot IDs to ordered coverage roles")
    sequence, beat_ranges = [], []
    cursor, used_ids, known_source_ids = 0, set(), set()
    for plan_index, source in enumerate(screenplay_plan["plans"]):
        if not isinstance(source, dict):
            raise SceneCoverageError(f"plans[{plan_index}] must be an object")
        source_id = source.get("shot_id")
        if not isinstance(source_id, str) or not source_id:
            raise SceneCoverageError(f"plans[{plan_index}].shot_id is required")
        if source_id in known_source_ids:
            raise SceneCoverageError(f"duplicate source shot_id: {source_id}")
        known_source_ids.add(source_id)
        if float(source.get("fps", fps)) != float(fps):
            raise SceneCoverageError("all source plans must use the same fps")
        duration = source.get("duration_seconds")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
            raise SceneCoverageError(f"{source_id}: duration_seconds must be positive and finite")
        total_frames = max(1, math.ceil(duration * fps - 1e-9))
        options = source.get("coverage_options")
        if not isinstance(options, list) or not options:
            raise SceneCoverageError(f"{source_id}: coverage_options are required")
        options_by_role = {}
        for option in options:
            if not isinstance(option, dict) or option.get("coverage_role") not in _ROLE_WEIGHT:
                raise SceneCoverageError(f"{source_id}: invalid coverage option")
            role = option["coverage_role"]
            if role in options_by_role:
                raise SceneCoverageError(f"{source_id}: duplicate coverage role {role}")
            options_by_role[role] = option
        roles = selections[source_id] if selections is not None and source_id in selections else list(options_by_role)
        if not isinstance(roles, list) or not roles:
            raise SceneCoverageError(f"{source_id}: selected coverage roles must be non-empty")
        if len(set(roles)) != len(roles):
            raise SceneCoverageError(f"{source_id}: duplicate selected coverage role")
        unknown = [role for role in roles if role not in options_by_role]
        if unknown:
            raise SceneCoverageError(f"{source_id}: unavailable coverage roles: {', '.join(unknown)}")
        meaningful = []
        for role in roles:
            priority = options_by_role[role].get("subject_priority")
            if not isinstance(priority, list) or not priority or any(not isinstance(x, str) or not x for x in priority):
                raise SceneCoverageError(f"{source_id}.{role}: subject_priority is required")
            if role == "two_shot" and len(set(priority)) < 2:
                continue
            meaningful.append(role)
        roles = meaningful
        if not roles:
            raise SceneCoverageError(f"{source_id}: no meaningful coverage roles remain")
        allocations = _allocate_frames(total_frames, roles)
        beat_start = cursor
        for role, frame_count in zip(roles, allocations):
            option = options_by_role[role]
            shot_id = _stable_shot_id(source_id, role)
            if shot_id in used_ids:
                raise SceneCoverageError(f"generated duplicate coverage shot_id: {shot_id}")
            used_ids.add(shot_id)
            shot_duration = frame_count / float(fps)
            plan = copy.deepcopy(source)
            plan["shot_id"] = shot_id
            plan["duration_seconds"] = shot_duration
            plan["timebase"] = dict(plan.get("timebase") or {})
            plan["timebase"].update({"unit": "seconds", "fps": float(fps), "duration": shot_duration})
            plan["camera"] = dict(plan.get("camera") or {})
            plan["camera"].update({
                "shot_size": option["shot_size"], "coverage_role": role,
                "composition": {"subject_priority": list(option["subject_priority"])},
            })
            for beat in plan.get("beats", []):
                interval = dict(beat.get("interval") or {})
                interval.update({"start": 0.0, "end": shot_duration})
                beat["interval"] = interval
            start_frame, end_frame = cursor, cursor + frame_count
            dialogue_owner = option.get("dialogue_owner")
            dialogue = any(item.get("dialogue_text") for item in plan.get("beats", []))
            sequence.append({
                "shot_id": shot_id, "source_shot_id": source_id,
                "source_beat_id": (source.get("beats") or [{}])[0].get("beat_id"),
                "scene_id": source.get("scene_id"), "coverage_role": role,
                "shot_size": option["shot_size"], "subject_priority": list(option["subject_priority"]),
                "dialogue_owner": dialogue_owner, "start_frame": start_frame, "end_frame": end_frame,
                "start_seconds": start_frame / float(fps), "duration_frames": frame_count,
                "duration_seconds": shot_duration, "transition_in": "cut" if sequence else "none",
                "audio": {"policy": "continuous_source", "source_shot_id": source_id,
                          "dialogue_owner": dialogue_owner, "enabled": dialogue},
                "director_plan": plan, "status": "review_required",
            })
            cursor = end_frame
        beat_ranges.append({
            "source_shot_id": source_id, "start_frame": beat_start, "end_frame": cursor,
            "duration_frames": cursor - beat_start, "duration_seconds": (cursor - beat_start) / float(fps),
        })
    if selections is not None:
        unknown_sources = sorted(set(selections) - known_source_ids)
        if unknown_sources:
            raise SceneCoverageError("selections reference unknown source shot IDs: " + ", ".join(unknown_sources))
    return {
        "schema_version": "1.0", "screenplay_id": screenplay_plan.get("screenplay_id"),
        "fps": float(fps), "status": "review_required",
        "timeline": {"unit": "frames", "total_frames": cursor, "duration_seconds": cursor / float(fps),
                     "cut_policy": "hard_cut", "audio_policy": "continuous_source_per_beat"},
        "beat_ranges": beat_ranges, "shots": sequence,
    }
