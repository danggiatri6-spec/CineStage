"""Bridge explicit speech-take alignment into native performance/lip-sync data.

No phoneme or viseme timing is inferred here. Every event must be supplied by
the provider, a forced aligner, or a human annotation and remain tied to a take.
"""
from __future__ import annotations

from cinestage.editorial.dialogue import AlignmentStatus, SpeechTake
from cinestage.editorial.performance import (
    PerformanceTrack,
    PhonemeEvent,
    phoneme_viseme_keyframes,
)


def speech_take_to_performance_track(
    take: SpeechTake,
    *,
    actor_id: str,
    fps_num: int,
    fps_den: int = 1,
    duration_frames: int,
) -> PerformanceTrack:
    """Create native mouth-performance data from fully explicit aligned labels."""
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
