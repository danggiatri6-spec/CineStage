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


def test_performance_track_samples_visemes_phonemes_and_acting_cues():
    track = PerformanceTrack(
        actor_id="lead", sample_rate=48000, fps_num=24,
        phonemes=(PhonemeEvent("a", 0, 1200, "open"), PhonemeEvent("m", 1200, 2400, "closed")),
        visemes=(VisemeKeyframe(0, 0.0, 0.0, 0.0), VisemeKeyframe(10, 1.0, 0.5, 0.25)),
        acting=(ActingCue(0, 12, "emotion", "sad", .7), ActingCue(12, 24, "gaze", "look_left")),
    )
    assert track.viseme_at(5) == (0.5, 0.25, 0.125)
    assert track.viseme_at(20) == (1.0, 0.5, 0.25)
    assert [item.phoneme for item in track.active_phonemes(1300)] == ["m"]
    assert [item.kind for item in track.active_acting_cues(12)] == ["gaze"]
    assert track.active_acting_cues(24) == ()


def test_performance_track_rejects_non_finite_duplicate_and_overlapping_timing():
    import math
    with pytest.raises(ValueError, match="between 0 and 1"):
        VisemeKeyframe(0, math.nan, 0.0, 0.0)
    with pytest.raises(ValueError, match="unique"):
        PerformanceTrack(
            actor_id="lead", sample_rate=48000, fps_num=24,
            visemes=(VisemeKeyframe(0, 0, 0, 0), VisemeKeyframe(0, 1, 1, 1)),
        )
    with pytest.raises(ValueError, match="must not overlap"):
        PerformanceTrack(
            actor_id="lead", sample_rate=48000, fps_num=24,
            phonemes=(PhonemeEvent("a", 0, 100, "open"), PhonemeEvent("b", 99, 200, "closed")),
        )


def test_acting_cue_rejects_non_finite_intensity():
    import math
    with pytest.raises(ValueError, match="intensity"):
        ActingCue(0, 10, "emotion", "happy", math.nan)


@pytest.mark.parametrize("value", [True, 1.5, "2", -1])
def test_frame_sample_clock_rejects_non_integer_or_negative_frames(value):
    with pytest.raises(ValueError):
        frame_boundary_to_sample(value, 24, 1, 48000)


@pytest.mark.parametrize("value", [True, 24.0, 0, -1])
def test_performance_track_rejects_invalid_integer_clock_fields(value):
    with pytest.raises(ValueError):
        PerformanceTrack(actor_id="lead", sample_rate=48000, fps_num=value)


def test_performance_track_requires_immutable_typed_event_collections():
    with pytest.raises(TypeError, match="immutable tuple"):
        PerformanceTrack(actor_id="lead", sample_rate=48000, fps_num=24,
                         visemes=[VisemeKeyframe(0, 0, 0, 0)])
    with pytest.raises(TypeError, match="VisemeKeyframe"):
        PerformanceTrack(actor_id="lead", sample_rate=48000, fps_num=24,
                         visemes=("not-a-keyframe",))


def test_performance_track_rejects_boolean_control_values_and_invalid_cue_kind():
    with pytest.raises(ValueError, match="between 0 and 1"):
        VisemeKeyframe(0, True, 0, 0)
    with pytest.raises(ValueError, match="kind"):
        ActingCue(0, 1, "unknown", "value")
