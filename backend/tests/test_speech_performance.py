import pytest

from cinestage.editorial.dialogue import (
    AlignmentStatus,
    SpeechAlignment,
    SpeechTake,
)
from cinestage.editorial.speech_performance import speech_take_to_performance_track
from cinestage.celstudio.performance_adapter import viseme_actions_for_celstudio


def make_aligned_take(**alignment_overrides):
    alignment = SpeechAlignment(
        start_sample=0,
        end_sample=48000,
        label="AA",
        phoneme="AA",
        viseme="AA",
        **alignment_overrides,
    )
    return SpeechTake(
        take_id="take-aligned",
        line_id="line-1",
        media_uri="asset://speech/take-aligned.wav",
        content_sha256="a" * 64,
        duration_samples=48000,
        sample_rate=48000,
        channels=1,
        provider_id="aligner",
        voice_profile_revision=1,
        alignment_status=AlignmentStatus.PROVIDER_SUPPLIED,
        alignment=(alignment,),
    )


def test_explicit_speech_alignment_maps_to_native_celstudio_mouth_actions():
    take = make_aligned_take()
    track = speech_take_to_performance_track(
        take, actor_id="hero", fps_num=24, duration_frames=24,
    )
    actions = viseme_actions_for_celstudio(track, duration_frames=24)
    mouth_open = [action for action in actions if action["channel"] == "mouth_open"]
    assert [(item["t"], item["value"]) for item in mouth_open] == [
        (0.0, 0.95),
        (1.0, 0.0),
    ]


def test_lip_sync_bridge_rejects_unaligned_take():
    take = SpeechTake(
        take_id="take-pending",
        line_id="line-1",
        media_uri="asset://speech/take-pending.wav",
        content_sha256="b" * 64,
        duration_samples=48000,
        sample_rate=48000,
        channels=1,
        voice_profile_revision=1,
        alignment_status=AlignmentStatus.PENDING,
    )
    with pytest.raises(ValueError, match="no completed alignment"):
        speech_take_to_performance_track(
            take, actor_id="hero", fps_num=24, duration_frames=24,
        )


def test_lip_sync_bridge_rejects_alignment_without_explicit_viseme():
    take = SpeechTake(
        take_id="take-word",
        line_id="line-1",
        media_uri="asset://speech/take-word.wav",
        content_sha256="c" * 64,
        duration_samples=48000,
        sample_rate=48000,
        channels=1,
        voice_profile_revision=1,
        alignment_status=AlignmentStatus.MANUAL,
        alignment=(SpeechAlignment(
            start_sample=0, end_sample=48000, label="word",
        ),),
    )
    with pytest.raises(ValueError, match="explicit phoneme and viseme"):
        speech_take_to_performance_track(
            take, actor_id="hero", fps_num=24, duration_frames=24,
        )


def test_lip_sync_bridge_fails_closed_on_unknown_viseme():
    take = make_aligned_take(viseme="UNMAPPED")
    with pytest.raises(ValueError, match="unsupported viseme"):
        speech_take_to_performance_track(
            take, actor_id="hero", fps_num=24, duration_frames=24,
        )
