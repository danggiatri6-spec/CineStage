import pytest

from cinestage.celstudio.performance_adapter import viseme_actions_for_celstudio
from cinestage.editorial.performance import PerformanceTrack, VisemeKeyframe


def test_viseme_track_projects_to_native_puppet_key_actions():
    track = PerformanceTrack(
        actor_id="lead",
        sample_rate=48000,
        fps_num=24,
        visemes=(
            VisemeKeyframe(12, 0.8, 0.4, 0.2),
            VisemeKeyframe(24, 0.2, 0.9, 0.7),
        ),
    )
    actions = viseme_actions_for_celstudio(
        track, duration_frames=48, actor_id="shot-lead"
    )

    assert len(actions) == 12
    assert {action["on"] for action in actions} == {"shot-lead"}
    assert {action["do"] for action in actions} == {"key"}
    assert {action["ease"] for action in actions} == {"linear"}
    assert all(set(action) == {"on", "do", "t", "channel", "value", "ease"} for action in actions)
    assert {action["channel"] for action in actions} == {"mouth_open", "mouth_w", "mouth_round"}
    mouth_open = [item for item in actions if item["channel"] == "mouth_open"]
    assert [(item["t"], item["value"]) for item in mouth_open] == [
        (0.0, 0.0), (0.5, 0.8), (1.0, 0.2), (2.0, 0.0)
    ]
    mouth_width = [item for item in actions if item["channel"] == "mouth_w"]
    assert [(item["t"], item["value"]) for item in mouth_width] == [
        (0.0, 1.0), (0.5, 0.4), (1.0, 0.9), (2.0, 1.0)
    ]


def test_viseme_projection_uses_the_exact_rational_frame_clock():
    track = PerformanceTrack(
        actor_id="lead",
        sample_rate=48000,
        fps_num=30000,
        fps_den=1001,
        visemes=(VisemeKeyframe(1, 0.5, 0.5, 0.5),),
    )
    actions = viseme_actions_for_celstudio(track, duration_frames=2)
    mouth_open = [item for item in actions if item["channel"] == "mouth_open"]
    assert mouth_open[1]["t"] == pytest.approx(1001 / 30000)


def test_viseme_projection_rejects_keyframes_outside_shot():
    track = PerformanceTrack(
        actor_id="lead", sample_rate=48000, fps_num=24,
        visemes=(VisemeKeyframe(25, 0.5, 0.5, 0.5),),
    )
    with pytest.raises(ValueError, match="beyond"):
        viseme_actions_for_celstudio(track, duration_frames=24)


def test_viseme_projection_returns_no_actions_for_empty_track():
    track = PerformanceTrack(actor_id="lead", sample_rate=48000, fps_num=24)
    assert viseme_actions_for_celstudio(track, duration_frames=24) == []



def test_viseme_projection_rejects_keys_that_celstudio_would_round_together():
    track = PerformanceTrack(
        actor_id="lead", sample_rate=48000, fps_num=30000,
        visemes=(
            VisemeKeyframe(0, 0.0, 1.0, 0.0),
            VisemeKeyframe(1, 0.8, 0.5, 0.2),
        ),
    )
    with pytest.raises(ValueError, match="collapse to the same"):
        viseme_actions_for_celstudio(track, duration_frames=2)


from cinestage.editorial.performance import PhonemeEvent, phoneme_viseme_keyframes


def test_aligned_phonemes_generate_sample_clock_viseme_curve_with_silence_gaps():
    track = PerformanceTrack(
        actor_id="lead",
        sample_rate=48000,
        fps_num=24,
        phonemes=(
            PhonemeEvent("AH", 2000, 6000, "AA"),
            PhonemeEvent("M", 8000, 10000, "MBP"),
        ),
    )
    keys = phoneme_viseme_keyframes(track, duration_frames=12)
    assert [(key.frame, key.mouth_open, key.mouth_w, key.mouth_round) for key in keys] == [
        (0, 0.0, 1.0, 0.0),
        (1, 0.95, 0.52, 0.05),
        (3, 0.0, 1.0, 0.0),
        (4, 0.0, 1.0, 0.0),
        (5, 0.0, 1.0, 0.0),
    ]


def test_adjacent_phonemes_transition_without_inserting_silence():
    track = PerformanceTrack(
        actor_id="lead",
        sample_rate=48000,
        fps_num=24,
        phonemes=(
            PhonemeEvent("AH", 0, 2000, "AA"),
            PhonemeEvent("M", 2000, 4000, "MBP"),
        ),
    )
    keys = phoneme_viseme_keyframes(track, duration_frames=8)
    assert [(key.frame, key.mouth_open) for key in keys] == [(0, 0.95), (1, 0.0)]


def test_phoneme_viseme_conversion_fails_closed_for_unknown_labels_and_out_of_range():
    unknown = PerformanceTrack(
        actor_id="lead", sample_rate=48000, fps_num=24,
        phonemes=(PhonemeEvent("X", 0, 2000, "unmapped"),),
    )
    with pytest.raises(ValueError, match="unsupported viseme"):
        phoneme_viseme_keyframes(unknown, duration_frames=8)

    outside = PerformanceTrack(
        actor_id="lead", sample_rate=48000, fps_num=24,
        phonemes=(PhonemeEvent("AA", 0, 2001, "AA"),),
    )
    with pytest.raises(ValueError, match="beyond"):
        phoneme_viseme_keyframes(outside, duration_frames=1)


def test_final_phoneme_closes_mouth_at_exclusive_shot_end_boundary():
    track = PerformanceTrack(
        actor_id="lead",
        sample_rate=48000,
        fps_num=24,
        phonemes=(PhonemeEvent("AA", 0, 48000, "AA"),),
    )
    keys = phoneme_viseme_keyframes(track, duration_frames=24)
    assert [(key.frame, key.mouth_open) for key in keys] == [
        (0, 0.95), (24, 0.0),
    ]
