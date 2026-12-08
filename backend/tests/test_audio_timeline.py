from __future__ import annotations

import pytest
from pydantic import ValidationError

from cinestage.editorial.audio import (
    AudioClip, AudioCue, AudioCueKind, AudioCueStatus, AudioMediaReference,
    AudioProvenanceKind, AudioTimeline, AudioTrack, AudioTrackKind,
)


def make_timeline(**kwargs):
    return AudioTimeline(
        project_id="film-1",
        frame_rate_numerator=kwargs.pop("fps_num", 24),
        frame_rate_denominator=kwargs.pop("fps_den", 1),
        **kwargs,
    )


def test_frame_sample_conversion_24fps():
    timeline = make_timeline()
    assert timeline.frame_to_sample(72) == 144000
    assert timeline.sample_to_frame(144000) == 72


def test_fractional_frame_rate_conversion_is_deterministic():
    timeline = make_timeline(fps_num=30000, fps_den=1001)
    assert timeline.frame_to_sample(30000) == 48048000
    assert timeline.frame_to_sample(30000, 44100) == 44144100
    assert timeline.sample_to_frame(48048000) == 30000


def test_rounding_ties_upward():
    timeline = make_timeline(fps_num=2, fps_den=1, target_sample_rate=1)
    assert timeline.frame_to_sample(1) == 1


def test_cue_requires_positive_interval_and_content():
    with pytest.raises(ValidationError, match="end_frame"):
        AudioCue(cue_id="cue", kind=AudioCueKind.DIALOGUE, start_frame=10,
                 end_frame=10, text="Hello")
    with pytest.raises(ValidationError, match="requires text or sound_description"):
        AudioCue(cue_id="cue", kind=AudioCueKind.SOUND_EFFECT,
                 start_frame=0, end_frame=24)


def test_audio_clip_validates_sample_range():
    with pytest.raises(ValidationError, match="source_out_sample"):
        AudioClip(
            clip_id="clip", media=AudioMediaReference(uri="audio.wav"),
            timeline_start_frame=0, source_in_sample=100, source_out_sample=100,
            sample_rate=48000, channels=2,
        )


def test_audio_track_order_and_global_ids():
    clip_a = AudioClip(
        clip_id="a", media=AudioMediaReference(uri="a.wav"),
        timeline_start_frame=0, source_out_sample=48000, sample_rate=48000, channels=2,
    )
    clip_b = AudioClip(
        clip_id="b", media=AudioMediaReference(uri="b.wav"),
        timeline_start_frame=24, source_out_sample=48000, sample_rate=48000, channels=2,
    )
    track = AudioTrack(track_id="dialogue", kind=AudioTrackKind.DIALOGUE,
                       clips=(clip_a, clip_b))
    timeline = make_timeline(tracks=(track,))
    assert timeline.tracks[0].clips == (clip_a, clip_b)

    duplicate = AudioTrack(track_id="music", kind=AudioTrackKind.MUSIC, clips=(clip_a,))
    with pytest.raises(ValidationError, match="globally unique"):
        make_timeline(tracks=(track, duplicate))


def test_clip_cue_reference_must_exist():
    clip = AudioClip(
        clip_id="a", cue_id="missing", media=AudioMediaReference(uri="a.wav"),
        timeline_start_frame=0, source_out_sample=48000, sample_rate=48000, channels=2,
    )
    track = AudioTrack(track_id="dialogue", kind=AudioTrackKind.DIALOGUE, clips=(clip,))
    with pytest.raises(ValidationError, match="unknown cue"):
        make_timeline(tracks=(track,))


def test_audio_provenance_is_explicit():
    media = AudioMediaReference(uri="generated.wav", provenance=AudioProvenanceKind.GENERATED,
                                provider_id="provider", model_id="tts-v1", job_id="job-1")
    assert media.provenance == AudioProvenanceKind.GENERATED


def test_cue_duration_samples_uses_boundary_difference():
    timeline = make_timeline(fps_num=30000, fps_den=1001)
    cue = AudioCue(cue_id="line", kind=AudioCueKind.DIALOGUE,
                   start_frame=10, end_frame=40, text="Hello")
    assert timeline.cue_duration_samples(cue) == (
        timeline.frame_to_sample(40) - timeline.frame_to_sample(10)
    )
