"""Transactional handoff from reviewed SpeechTake alignment into an Episode timeline."""
from __future__ import annotations

from fractions import Fraction

from cinestage.editorial.dialogue import DialogueLine, SpeechTake, TakeReviewStatus
from cinestage.editorial.speech_performance import speech_take_actions_for_celstudio


class SpeechLipSyncImportRejected(ValueError):
    """The requested lip-sync edit cannot be safely committed to this Episode."""


_MOUTH_CHANNELS = {"mouth_open", "mouth_w", "mouth_round"}
_MOUTH_DEFAULTS = {"mouth_open": 0.0, "mouth_w": 1.0, "mouth_round": 0.0}


def _line_scoped_actions(line, take, *, actor_id, fps, shot_duration_frames):
    """Project only the dialogue line interval, with neutral boundary keys."""
    generated = speech_take_actions_for_celstudio(
        line, take, actor_id=actor_id, fps_num=fps,
        shot_start_frame=0, shot_duration_frames=shot_duration_frames,
    )
    start_frame, end_frame = line.start_frame, line.end_frame
    by_channel = {channel: {} for channel in _MOUTH_CHANNELS}
    for action in generated:
        channel = action.get("channel")
        if channel not in _MOUTH_CHANNELS:
            continue
        frame = round(float(action["t"]) * fps)
        if start_frame <= frame <= end_frame:
            by_channel[channel][frame] = float(action["value"])

    for channel, default in _MOUTH_DEFAULTS.items():
        by_channel[channel].setdefault(start_frame, default)
        by_channel[channel][end_frame] = default

    actions = []
    for channel in ("mouth_open", "mouth_w", "mouth_round"):
        for frame, value in sorted(by_channel[channel].items()):
            actions.append({
                "on": actor_id, "do": "key",
                "t": float(Fraction(frame, fps)),
                "channel": channel, "value": value, "ease": "linear",
            })
    return actions



def import_speech_take_lipsync_into_episode(
    line: DialogueLine,
    take: SpeechTake,
    adapter,
    series_root,
    episode_id: str,
    *,
    shot_id: str,
    actor_id: str,
    expected_revision: int,
    replace_existing_mouth_keys: bool = False,
) -> dict:
    """Validate a take against the real Episode and atomically append native mouth keys."""
    if not isinstance(line, DialogueLine) or not isinstance(take, SpeechTake):
        raise TypeError("line and take must be DialogueLine and SpeechTake")
    if not isinstance(shot_id, str) or not shot_id.strip():
        raise ValueError("shot_id is required")
    if line.shot_id is not None and line.shot_id != shot_id:
        raise SpeechLipSyncImportRejected("dialogue line is bound to a different shot")
    if take.review_status != TakeReviewStatus.APPROVED:
        raise SpeechLipSyncImportRejected("speech take must be explicitly approved before native lip-sync import")
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError("actor_id is required")
    if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
        raise ValueError("expected_revision must be a non-negative integer")
    if not isinstance(replace_existing_mouth_keys, bool):
        raise ValueError("replace_existing_mouth_keys must be boolean")

    loaded = adapter.load_episode(series_root, episode_id)
    if loaded["revision"] != expected_revision:
        raise SpeechLipSyncImportRejected(
            f"Episode revision conflict: expected {expected_revision}, found {loaded['revision']}"
        )
    script = loaded["script"]
    shots = script.get("shots")
    if not isinstance(shots, list):
        raise SpeechLipSyncImportRejected("Episode Script has no shots array")
    matches = [shot for shot in shots if isinstance(shot, dict) and shot.get("id") == shot_id]
    if len(matches) != 1:
        raise SpeechLipSyncImportRejected("shot_id must identify exactly one Episode shot")
    shot = matches[0]
    actors = shot.get("actors")
    if not isinstance(actors, list):
        raise SpeechLipSyncImportRejected("target shot has no actor list")
    actor_matches = [
        actor for actor in actors
        if isinstance(actor, dict) and actor.get("id") == actor_id
    ]
    if len(actor_matches) != 1:
        raise SpeechLipSyncImportRejected("actor_id must identify exactly one actor in the target shot")
    if actor_matches[0].get("character") != line.character_id:
        raise SpeechLipSyncImportRejected(
            "dialogue line character_id does not match the mapped CelStudio actor character"
        )

    fps = script.get("fps")
    if not isinstance(fps, int) or isinstance(fps, bool) or fps <= 0:
        raise SpeechLipSyncImportRejected("native CelStudio Episode requires a positive integer FPS")
    duration = shot.get("duration")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration <= 0:
        raise SpeechLipSyncImportRejected("target shot has an invalid duration")
    duration_frames_float = duration * fps
    duration_frames = round(duration_frames_float)
    if abs(duration_frames_float - duration_frames) > 1e-6:
        raise SpeechLipSyncImportRejected("shot duration does not align to the native integer frame clock")

    actions = _line_scoped_actions(
        line, take, actor_id=actor_id, fps=fps,
        shot_duration_frames=duration_frames,
    )
    existing = shot.get("actions", [])
    if not isinstance(existing, list):
        raise SpeechLipSyncImportRejected("target shot actions must be a list")
    line_start_seconds = float(Fraction(line.start_frame, fps))
    line_end_seconds = float(Fraction(line.end_frame, fps))
    existing_at_end = {
        action.get("channel")
        for action in existing
        if isinstance(action, dict)
        and action.get("on") == actor_id
        and action.get("do") == "key"
        and action.get("channel") in _MOUTH_CHANNELS
        and isinstance(action.get("t"), (int, float))
        and not isinstance(action.get("t"), bool)
        and action["t"] == line_end_seconds
    }
    # If another dialogue line already begins at this exclusive end boundary,
    # preserve its key rather than inserting a duplicate neutral key over it.
    actions = [
        action for action in actions
        if not (action["t"] == line_end_seconds and action["channel"] in existing_at_end)
    ]

    existing_indices = []
    conflicts = []
    for index, action in enumerate(existing):
        if not (
            isinstance(action, dict)
            and action.get("on") == actor_id
            and action.get("do") == "key"
            and action.get("channel") in _MOUTH_CHANNELS
            and isinstance(action.get("t"), (int, float))
            and not isinstance(action.get("t"), bool)
            and line_start_seconds <= action["t"] < line_end_seconds
        ):
            continue
        existing_indices.append(index)
        is_neutral = action.get("value") == _MOUTH_DEFAULTS[action["channel"]]
        if action["t"] != line_start_seconds or not is_neutral:
            conflicts.append(index)

    if conflicts and not replace_existing_mouth_keys:
        raise SpeechLipSyncImportRejected(
            "target actor already has mouth keyframes in this dialogue interval; explicit replacement approval is required"
        )

    operations = [
        {"type": "remove_action", "shot_id": shot_id, "index": index}
        for index in reversed(existing_indices)
        if index in conflicts or (
            isinstance(existing[index], dict)
            and existing[index].get("t") == line_start_seconds
            and existing[index].get("value") == _MOUTH_DEFAULTS.get(existing[index].get("channel"))
        )
    ]
    operations.extend(
        {"type": "add_action", "shot_id": shot_id, "action": action}
        for action in actions
    )
    if not operations:
        raise SpeechLipSyncImportRejected("speech take produced no native mouth actions")

    try:
        timeline = adapter.patch_episode_timeline(
            series_root,
            episode_id,
            operations,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise SpeechLipSyncImportRejected(f"Episode revision conflict or native validation failure: {exc}") from exc
        raise

    return {
        "saved": True,
        "episode_id": episode_id,
        "shot_id": shot_id,
        "actor_id": actor_id,
        "action_count": len(actions),
        "replaced_action_count": len(existing_indices),
        "revision": timeline["revision"],
    }
