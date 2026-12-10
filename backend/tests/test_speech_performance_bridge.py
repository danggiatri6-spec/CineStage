import pytest

from cinestage.editorial.dialogue import (
    AlignmentStatus, DialogueLine, SpeechAlignment, SpeechTake,
)
from cinestage.editorial.speech_performance import (
    performance_track_from_speech_take,
    speech_take_actions_for_celstudio,
)


def make_line(**changes):
    values = dict(
        line_id="line-1", character_id="hero", text="你好",
        locale="zh-CN", voice_profile_id="voice-1",
        start_frame=24, end_frame=72,
    )
    values.update(changes)
    return DialogueLine(**values)


def make_take(**changes):
    values = dict(
        take_id="take-1", line_id="line-1",
        media_uri="asset://speech/take-1.wav", content_sha256="a" * 64,
        duration_samples=48000, sample_rate=48000, channels=1,
        voice_profile_revision=1,
        alignment_status=AlignmentStatus.MANUAL,
        alignment=(
            SpeechAlignment(start_sample=0, end_sample=12000, label="AA",
                            phoneme="a", viseme="AA"),
            SpeechAlignment(start_sample=12000, end_sample=24000, label="MBP",
                            phoneme="m", viseme="MBP"),
        ),
    )
    values.update(changes)
    return SpeechTake(**values)


def test_speech_take_alignment_projects_to_shot_local_native_mouth_actions():
    actions = speech_take_actions_for_celstudio(
        make_line(), make_take(), actor_id="cel-hero",
        fps_num=24, shot_start_frame=0, shot_duration_frames=96,
    )
    mouth = [item for item in actions if item["channel"] == "mouth_open"]
    assert {item["on"] for item in actions} == {"cel-hero"}
    assert [(item["t"], item["value"]) for item in mouth] == [
        (0.0, 0.0), (1.0, 0.95), (1.25, 0.0), (4.0, 0.0)
    ]


def test_speech_alignment_is_not_guessed_when_missing_or_pending():
    with pytest.raises(ValueError, match="no usable explicit"):
        performance_track_from_speech_take(
            make_line(), make_take(alignment=(), alignment_status=AlignmentStatus.PENDING),
            actor_id="cel-hero", fps_num=24, shot_start_frame=0,
            shot_duration_frames=96,
        )
    with pytest.raises(ValueError, match="no usable explicit"):
        performance_track_from_speech_take(
            make_line(), make_take(alignment_status=AlignmentStatus.UNAVAILABLE),
            actor_id="cel-hero", fps_num=24, shot_start_frame=0,
            shot_duration_frames=96,
        )


def test_speech_alignment_requires_both_explicit_phoneme_and_viseme():
    incomplete = SpeechAlignment(
        start_sample=0, end_sample=1000, label="unmapped", phoneme="a"
    )
    with pytest.raises(ValueError, match="both phoneme and viseme"):
        performance_track_from_speech_take(
            make_line(), make_take(alignment=(incomplete,)),
            actor_id="cel-hero", fps_num=24, shot_start_frame=0,
            shot_duration_frames=96,
        )


def test_speech_take_must_match_line_and_fit_allocated_timeline():
    with pytest.raises(ValueError, match="different dialogue line"):
        performance_track_from_speech_take(
            make_line(), make_take(line_id="other"),
            actor_id="cel-hero", fps_num=24, shot_start_frame=0,
            shot_duration_frames=96,
        )
    with pytest.raises(ValueError, match="allocated frame range"):
        performance_track_from_speech_take(
            make_line(end_frame=30), make_take(),
            actor_id="cel-hero", fps_num=24, shot_start_frame=0,
            shot_duration_frames=96,
        )


def test_speech_take_alignment_rejects_unknown_viseme_and_shot_overflow():
    bad = SpeechAlignment(
        start_sample=0, end_sample=1000, label="bad",
        phoneme="x", viseme="NOT_A_VISEME",
    )
    with pytest.raises(ValueError, match="unsupported viseme"):
        performance_track_from_speech_take(
            make_line(), make_take(alignment=(bad,)),
            actor_id="cel-hero", fps_num=24, shot_start_frame=0,
            shot_duration_frames=96,
        )
    with pytest.raises(ValueError, match="outside the target shot"):
        performance_track_from_speech_take(
            make_line(), make_take(),
            actor_id="cel-hero", fps_num=24, shot_start_frame=48,
            shot_duration_frames=24,
        )
