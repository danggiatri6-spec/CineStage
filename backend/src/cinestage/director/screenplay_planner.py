"""Deterministic screenplay structure -> reviewable DirectorPlan shots.

This module deliberately accepts structured screenplay data. Natural-language
interpretation belongs in an optional upstream LLM adapter; shot timing, IDs,
coverage defaults and DirectorPlan construction remain deterministic here.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any


class ScreenplayPlanningError(ValueError):
    """The structured screenplay cannot be converted without guessing."""


def _stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"


def _duration(item: dict[str, Any], words: int, words_per_second: float, default_pause: float) -> float:
    explicit = item.get("duration_seconds")
    if explicit is not None:
        value = float(explicit)
    else:
        # 2.7 spoken words/second plus a short acting beat.
        value = max(1.2, words / words_per_second + default_pause)
    if not math.isfinite(value) or value <= 0 or value > 120:
        raise ScreenplayPlanningError("Each dialogue/action duration must be in (0, 120] seconds")
    return round(value, 3)


def plan_screenplay(
    screenplay: dict[str, Any],
    *,
    fps: float = 24.0,
    words_per_second: float = 2.7,
    pause_seconds: float = 0.45,
) -> dict[str, Any]:
    """Create one deterministic DirectorPlan per dialogue/action beat.

    Input format:
      {screenplay_id, scenes:[{scene_id, summary, set_id, characters:[actor_id],
       beats:[{type:'dialogue', speaker, text, duration_seconds?, emotion?}
              | {type:'action', actor_id?, text, duration_seconds?}]}]}

    Positioning is a declared staging default (screen-left/right), not inferred
    physical choreography. Plans are review_required until a director approves.
    """
    if not isinstance(screenplay, dict) or not isinstance(screenplay.get("scenes"), list):
        raise ScreenplayPlanningError("screenplay.scenes must be an array")
    if not math.isfinite(float(fps)) or fps <= 0 or fps > 120:
        raise ScreenplayPlanningError("fps must be in (0, 120]")
    if not math.isfinite(float(words_per_second)) or words_per_second <= 0:
        raise ScreenplayPlanningError("words_per_second must be positive")
    if not math.isfinite(float(pause_seconds)) or pause_seconds < 0 or pause_seconds > 10:
        raise ScreenplayPlanningError("pause_seconds must be in [0, 10]")

    screenplay_id = str(screenplay.get("screenplay_id") or "screenplay")
    result: list[dict[str, Any]] = []
    used_shot_ids: set[str] = set()

    for scene_index, scene in enumerate(screenplay["scenes"]):
        if not isinstance(scene, dict):
            raise ScreenplayPlanningError(f"scenes[{scene_index}] must be an object")
        scene_id = str(scene.get("scene_id") or f"scene-{scene_index + 1:03d}")
        actors = scene.get("characters")
        beats = scene.get("beats")
        if not isinstance(actors, list) or not actors or any(not isinstance(a, str) or not a.strip() for a in actors):
            raise ScreenplayPlanningError(f"{scene_id}: characters must contain actor IDs")
        if len(set(actors)) != len(actors):
            raise ScreenplayPlanningError(f"{scene_id}: duplicate actor IDs")
        if not isinstance(beats, list) or not beats:
            raise ScreenplayPlanningError(f"{scene_id}: beats must be a non-empty array")
        unknown = sorted({
            str(b.get("speaker") if b.get("type") == "dialogue" else b.get("actor_id"))
            for b in beats if isinstance(b, dict)
            if (b.get("speaker") if b.get("type") == "dialogue" else b.get("actor_id")) is not None
        } - set(actors))
        if unknown:
            raise ScreenplayPlanningError(f"{scene_id}: beat references unknown actors: {', '.join(unknown)}")

        for beat_index, beat in enumerate(beats):
            if not isinstance(beat, dict) or beat.get("type") not in {"dialogue", "action"}:
                raise ScreenplayPlanningError(f"{scene_id}.beats[{beat_index}]: type must be dialogue or action")
            text = str(beat.get("text") or "").strip()
            if not text:
                raise ScreenplayPlanningError(f"{scene_id}.beats[{beat_index}]: text is required")
            speaker = beat.get("speaker") if beat["type"] == "dialogue" else beat.get("actor_id")
            if beat["type"] == "dialogue" and speaker not in actors:
                raise ScreenplayPlanningError(f"{scene_id}.beats[{beat_index}]: dialogue speaker must be a scene character")
            duration = _duration(beat, len(re.findall(r"\S+", text)), float(words_per_second), float(pause_seconds))
            shot_id = str(beat.get("shot_id") or _stable_id("shot", screenplay_id, scene_id, str(beat_index), text))
            if shot_id in used_shot_ids:
                raise ScreenplayPlanningError(f"duplicate generated shot_id: {shot_id}")
            used_shot_ids.add(shot_id)

            participants = list(actors)
            blocking = []
            performances = []
            count = len(participants)
            for actor_index, actor_id in enumerate(participants):
                # Stable two-dimensional staging, with an explicit screen-axis facing.
                x = (actor_index - (count - 1) / 2.0) * 1.8
                yaw = math.pi / 2 if x <= 0 else -math.pi / 2
                blocking.append({
                    "actor_id": actor_id,
                    "character_version_id": f"unresolved:{actor_id}",
                    "root_transform": {
                        "position": {"x": round(x, 4), "y": 0.0, "z": 0.0},
                        "rotation": {"x": 0.0, "y": round(math.sin(yaw / 2), 7),
                                     "z": 0.0, "w": round(math.cos(yaw / 2), 7)},
                    },
                    "screen_side": "left" if x < 0 else "right" if x > 0 else "center",
                })
                performance = {"actor_id": actor_id}
                if beat["type"] == "dialogue" and actor_id == speaker:
                    performance["performance_notes"] = beat.get("delivery") or "Deliver the supplied line naturally"
                    if beat.get("emotion"):
                        performance["emotional_state"] = beat["emotion"]
                elif beat["type"] == "dialogue":
                    performance["gaze_target"] = {"entity": {"entity_id": speaker}}
                    performance["performance_notes"] = "Listen and react; do not invent dialogue"
                performances.append(performance)

            if beat["type"] == "dialogue":
                dram_func = "dialogue_delivery"
                camera_size = "MCU" if count <= 2 else "MS"
                initiator = speaker
                dialogue_text = text
                action_text = beat.get("delivery") or "Speak the supplied dialogue"
            else:
                dram_func = "physical_action"
                camera_size = "MS" if count <= 2 else "WS"
                initiator = speaker
                dialogue_text = None
                action_text = text

            # Coverage is an editorial proposal, not a claim that the native
            # CelStudio camera has already rendered these framings. Keep it
            # separate from the single importable DirectorPlan until a director
            # approves a specific coverage sequence.
            coverage = []
            if beat["type"] == "dialogue":
                coverage.append({
                    "coverage_role": "speaker_close_up",
                    "shot_size": "MCU",
                    "subject_priority": [speaker],
                    "dialogue_owner": speaker,
                    "recommended": True,
                    "reason": "Prioritize readable dialogue delivery and facial performance",
                })
                listeners = [actor for actor in participants if actor != speaker]
                if listeners:
                    coverage.append({
                        "coverage_role": "listener_reaction",
                        "shot_size": "CU",
                        "subject_priority": listeners,
                        "dialogue_owner": None,
                        "recommended": False,
                        "reason": "Capture the listener's response as an optional editorial insert",
                    })
                coverage.append({
                    "coverage_role": "two_shot",
                    "shot_size": "MS",
                    "subject_priority": participants,
                    "dialogue_owner": None,
                    "recommended": False,
                    "reason": "Maintain spatial relationship and screen direction",
                })
            else:
                coverage.append({
                    "coverage_role": "action_master",
                    "shot_size": "WS" if count > 1 else "MS",
                    "subject_priority": [initiator] if initiator else participants,
                    "dialogue_owner": None,
                    "recommended": True,
                    "reason": "Keep the action and its spatial context legible",
                })

            result.append({
                "schema_version": "1.0",
                "intent_id": _stable_id("intent", screenplay_id, scene_id, str(beat_index)),
                "revision_id": "1",
                "status": "review_required",
                "timebase": {"unit": "seconds", "fps": float(fps), "duration": duration},
                "fps": float(fps),
                "duration_seconds": duration,
                "scene_summary": str(scene.get("summary") or scene_id) + ": " + text,
                "coordinate_system": {
                    "handedness": "right", "up": "+Y", "forward": "+Z",
                    "unit": "meters", "origin_description": "Deterministic provisional stage origin",
                },
                "participants": [
                    {"actor_id": actor, "character_version_id": f"unresolved:{actor}"}
                    for actor in participants
                ],
                "blocking": blocking,
                "performances": performances,
                "interactions": [],
                "camera": {
                    "shot_size": camera_size, "angle": "eye_level",
                    "coverage_role": "single" if count <= 2 else "two_shot",
                    "composition": {"subject_priority": [initiator] if initiator else participants},
                },
                "beats": [{
                    "beat_id": f"{scene_id}-beat-{beat_index + 1:03d}",
                    "interval": {"start": 0.0, "end": duration},
                    "dramatic_function": dram_func,
                    "initiator": initiator,
                    "action": action_text,
                    "dialogue_text": dialogue_text,
                    "emotional_turn": beat.get("emotion"),
                    "pause": float(pause_seconds),
                }],
                "constraints": [{
                    "constraint_id": f"{scene_id}-asset-mapping",
                    "kind": "resolve_character_assets_and_set",
                    "priority": "hard", "source": "system_rule",
                    "status": "unresolved", "participants": participants,
                    "parameters": {"set_id": scene.get("set_id")},
                    "evidence": ["Provisional staging only; explicit CelStudio asset mapping is required"],
                }],
                "scene_id": scene_id, "shot_id": shot_id,
                "coverage_options": coverage,
            })
    return {"screenplay_id": screenplay_id, "plans": result, "status": "review_required"}
