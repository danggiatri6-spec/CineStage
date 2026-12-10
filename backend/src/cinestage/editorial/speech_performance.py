"""Bridge reviewed SpeechTake alignment into native CelStudio mouth keys.

No alignment is inferred here. Every sample interval must carry explicit
phoneme and viseme labels and remain bound to the exact speech take.
"""
from __future__ import annotations

from cinestage.celstudio.performance_adapter import viseme_actions_for_celstudio
from cinestage.editorial.dialogue import AlignmentStatus, DialogueLine, SpeechTake
from cinestage.editorial.performance import (
    PerformanceTrack,
    PhonemeEvent,
    phoneme_viseme_keyframes,
    frame_boundary_to_sample,
)


_VALID_ALIGNMENT_STATUSES = {
    AlignmentStatus.PROVIDER_SUPPLIED,
    AlignmentStatus.FORCED,
    AlignmentStatus.MANUAL,
}


def performance_track_from_speech_take(
    line: DialogueLine,
    take: SpeechTake,
    *,
    actor_id: str,
    fps_num: int,
    fps_den: int = 1,
    shot_start_frame: int,
    shot_duration_frames: int,
) -> PerformanceTrack:
    """Build a shot-local performance track from an explicitly aligned take."""
    if not isinstance(line, DialogueLine) or not isinstance(take, SpeechTake):
        raise TypeError("line and take must be DialogueLine and SpeechTake records")
    if take.line_id != line.line_id:
        raise ValueError("speech take belongs to a different dialogue line")
    if take.alignment_status not in _VALID_ALIGNMENT_STATUSES or not take.alignment:
        raise ValueError("speech take has no usable explicit phoneme alignment")
    if any(item.phoneme is None or item.viseme is None for item in take.alignment):
        raise ValueError("every alignment interval must provide both phoneme and viseme labels")
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError("actor_id must be a non-empty mapped CelStudio actor id")
    for name, value, minimum in (
        ("fps_num", fps_num, 1),
        ("fps_den", fps_den, 1),
        ("shot_start_frame", shot_start_frame, 0),
        ("shot_duration_frames", shot_duration_frames, 1),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")

    shot_end_frame = shot_start_frame + shot_duration_frames
    if line.start_frame < shot_start_frame or line.end_frame > shot_end_frame:
        raise ValueError("dialogue line lies outside the target shot")
    line_capacity = frame_boundary_to_sample(
        line.end_frame - line.start_frame, fps_num, fps_den, take.sample_rate
    )
    if take.duration_samples > line_capacity:
        raise ValueError("speech take duration exceeds the dialogue line's allocated frame range")
    shot_capacity = frame_boundary_to_sample(
        shot_duration_frames, fps_num, fps_den, take.sample_rate
    )
    offset_samples = frame_boundary_to_sample(
        line.start_frame - shot_start_frame, fps_num, fps_den, take.sample_rate
    )
    if offset_samples + take.duration_samples > shot_capacity:
        raise ValueError("speech take extends beyond the target shot")

    phonemes = tuple(
        PhonemeEvent(
            phoneme=item.phoneme,
            viseme=item.viseme,
            start_sample=item.start_sample + offset_samples,
            end_sample=item.end_sample + offset_samples,
        )
        for item in take.alignment
    )
    aligned = PerformanceTrack(
        actor_id=actor_id,
        sample_rate=take.sample_rate,
        fps_num=fps_num,
        fps_den=fps_den,
        phonemes=phonemes,
    )
    visemes = phoneme_viseme_keyframes(aligned, duration_frames=shot_duration_frames)
    return PerformanceTrack(
        actor_id=actor_id,
        sample_rate=take.sample_rate,
        fps_num=fps_num,
        fps_den=fps_den,
        phonemes=phonemes,
        visemes=visemes,
    )


def speech_take_actions_for_celstudio(
    line: DialogueLine,
    take: SpeechTake,
    *,
    actor_id: str,
    fps_num: int,
    fps_den: int = 1,
    shot_start_frame: int,
    shot_duration_frames: int,
) -> list[dict]:
    """Return native Puppet mouth actions for an explicitly aligned dialogue take."""
    track = performance_track_from_speech_take(
        line, take, actor_id=actor_id, fps_num=fps_num, fps_den=fps_den,
        shot_start_frame=shot_start_frame, shot_duration_frames=shot_duration_frames,
    )
    return viseme_actions_for_celstudio(track, duration_frames=shot_duration_frames)


def speech_take_to_performance_track(
    take: SpeechTake,
    *,
    actor_id: str,
    fps_num: int,
    fps_den: int = 1,
    duration_frames: int,
) -> PerformanceTrack:
    """Create a take-relative performance track when no dialogue offset is needed."""
    if not isinstance(take, SpeechTake):
        raise TypeError("take must be a SpeechTake")
    if take.alignment_status in {AlignmentStatus.UNAVAILABLE, AlignmentStatus.PENDING}:
        raise ValueError("speech take has no completed alignment")
    if not take.alignment:
        raise ValueError("speech take alignment is empty")
    if any(item.phoneme is None or item.viseme is None for item in take.alignment):
        raise ValueError("every lip-sync alignment item must provide explicit phoneme and viseme labels")
    phonemes = tuple(
        PhonemeEvent(
            phoneme=item.phoneme,
            start_sample=item.start_sample,
            end_sample=item.end_sample,
            viseme=item.viseme,
        )
        for item in take.alignment
    )
    base = PerformanceTrack(
        actor_id=actor_id,
        sample_rate=take.sample_rate,
        fps_num=fps_num,
        fps_den=fps_den,
        phonemes=phonemes,
    )
    visemes = phoneme_viseme_keyframes(base, duration_frames=duration_frames)
    return PerformanceTrack(
        actor_id=actor_id,
        sample_rate=take.sample_rate,
        fps_num=fps_num,
        fps_den=fps_den,
        phonemes=phonemes,
        visemes=visemes,
    )
