import pytest

from cinestage.editorial.performance import (
    ActingCue, PerformanceTrack, PhonemeEvent, VisemeKeyframe,
    frame_boundary_to_sample, sample_boundary_to_frame,
)


def test_frame_sample_clock_is_exact_for_24fps():
    assert frame_boundary_to_sample(24, 24, 1, 48000) == 48000
    assert frame_boundary_to_sample(12, 24, 1, 48000) == 24000


def test_non_integer_frame_rate_uses_absolute_clock_and_rounds_ties_up():
    assert frame_boundary_to_sample(1, 30000, 1001, 48000) == 1602


def test_inverse_clock_maps_audio_samples_back_to_video_frames():
    assert sample_boundary_to_frame(48000, 24, 1, 48000) == 24
    assert sample_boundary_to_frame(1602, 30000, 1001, 48000) == 1
    track = PerformanceTrack(actor_id="lead", sample_rate=48000, fps_num=24)
    assert track.sample_to_frame(track.frame_to_sample(137)) == 137


def test_performance_track_rejects_unsorted_visemes():
    with pytest.raises(ValueError, match="ordered"):
        PerformanceTrack(
            actor_id="lead", sample_rate=48000, fps_num=24,
            visemes=(VisemeKeyframe(10, .2, .1, .1), VisemeKeyframe(2, .1, .1, .1)),
        )


def test_performance_track_combines_dialogue_and_acting_clocks():
    track = PerformanceTrack(
        actor_id="lead", sample_rate=48000, fps_num=24,
        phonemes=(PhonemeEvent("a", 0, 1200, "open"),),
        visemes=(VisemeKeyframe(0, .8, .1, .1),),
        acting=(ActingCue(0, 24, "emotion", "sad", .7),),
    )
    assert track.frame_to_sample(24) == 48000
