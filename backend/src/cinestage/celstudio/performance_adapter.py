"""Project renderer-neutral viseme tracks onto CelStudio v2 actor key actions.

This adapter only projects the three mouth channels explicitly supported by
the pinned CelStudio Puppet. Emotion, gaze, gesture and body cues remain
separate editorial data until a reviewed semantic mapping is supplied.
"""
from __future__ import annotations

from fractions import Fraction

from cinestage.editorial.performance import PerformanceTrack


_PUPPET_MOUTH_DEFAULTS = {
    "mouth_open": 0.0,
    "mouth_w": 1.0,
    "mouth_round": 0.0,
}


def viseme_actions_for_celstudio(
    track: PerformanceTrack,
    *,
    duration_frames: int,
    actor_id: str | None = None,
) -> list[dict]:
    """Return native key actions with linear mouth interpolation.

    duration_frames is the shot's exclusive end boundary. Actions include a
    neutral mouth at frame zero and at the shot end when needed, preventing a
    viseme from leaking into silence before or after dialogue.
    """
    if not isinstance(track, PerformanceTrack):
        raise TypeError("track must be a PerformanceTrack")
    if not isinstance(duration_frames, int) or isinstance(duration_frames, bool) or duration_frames < 0:
        raise ValueError("duration_frames must be a non-negative integer")
    target_actor = track.actor_id if actor_id is None else actor_id
    if not isinstance(target_actor, str) or not target_actor.strip():
        raise ValueError("actor_id must be a non-empty string")

    if not track.visemes:
        return []
    if any(key.frame > duration_frames for key in track.visemes):
        raise ValueError("viseme keyframe lies beyond the shot duration")

    values_by_channel = {
        "mouth_open": [(key.frame, float(key.mouth_open)) for key in track.visemes],
        "mouth_w": [(key.frame, float(key.mouth_w)) for key in track.visemes],
        "mouth_round": [(key.frame, float(key.mouth_round)) for key in track.visemes],
    }
    actions: list[tuple[int, int, dict]] = []
    channel_order = ("mouth_open", "mouth_w", "mouth_round")
    for order, channel in enumerate(channel_order):
        keys = values_by_channel[channel]
        if keys[0][0] != 0:
            keys.insert(0, (0, _PUPPET_MOUTH_DEFAULTS[channel]))
        if keys[-1][0] != duration_frames:
            keys.append((duration_frames, _PUPPET_MOUTH_DEFAULTS[channel]))
        exact_times = [
            float(Fraction(frame * track.fps_den, track.fps_num))
            for frame, _ in keys
        ]
        celstudio_times = [round(seconds, 4) for seconds in exact_times]
        if len(celstudio_times) != len(set(celstudio_times)):
            raise ValueError(
                f"viseme frames collapse to the same CelStudio 1e-4-second key time on {channel}"
            )
        for (frame, value), seconds in zip(keys, exact_times):
            actions.append((frame, order, {
                "on": target_actor,
                "do": "key",
                "t": seconds,
                "channel": channel,
                "value": value,
                "ease": "linear",
            }))

    actions.sort(key=lambda item: (item[0], item[1]))
    return [action for _, _, action in actions]
