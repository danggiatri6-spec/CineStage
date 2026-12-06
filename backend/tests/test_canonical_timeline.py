from __future__ import annotations

import pytest
from pydantic import ValidationError

from cinestage.editorial.timeline import (
    CanonicalTimeline,
    FrameRate,
    MediaKind,
    MediaReference,
    Resolution,
    TimelineClip,
    TimelineTrack,
    TimelineTransition,
    TrackKind,
    TransitionKind,
)


def clip(clip_id: str, start: int, duration: int = 24) -> TimelineClip:
    return TimelineClip(
        clip_id=clip_id,
        media_kind=MediaKind.VIDEO,
        media=MediaReference(asset_version_id=f"asset-{clip_id}-v1"),
        start_frame=start,
        duration_frames=duration,
    )


def timeline(*tracks: TimelineTrack, transitions=()) -> CanonicalTimeline:
    return CanonicalTimeline(
        project_id="project-1",
        frame_rate=FrameRate(numerator=24),
        resolution=Resolution(width=1920, height=1080),
        tracks=tracks,
        transitions=transitions,
    )


def test_canonical_timeline_uses_integer_frames_and_exact_duration():
    value = timeline(TimelineTrack(
        track_id="picture",
        kind=TrackKind.VIDEO,
        clips=(clip("shot-1", 0, 48), clip("shot-2", 48, 24)),
    ))
    assert value.duration_frames == 72
    assert value.duration_seconds == 3.0
    assert value.model_dump()["kind"] == "canonical_timeline"


def test_timeline_supports_rational_frame_rates():
    value = timeline(TimelineTrack(
        track_id="picture", kind=TrackKind.VIDEO, clips=(clip("shot-1", 0, 48),)
    ))
    value = value.model_copy(update={"frame_rate": FrameRate(numerator=30000, denominator=1001)})
    assert value.duration_seconds == pytest.approx(48 * 1001 / 30000)


def test_track_rejects_overlapping_clips():
    with pytest.raises(ValidationError, match="cannot overlap"):
        TimelineTrack(
            track_id="picture",
            kind=TrackKind.VIDEO,
            clips=(clip("shot-1", 0, 48), clip("shot-2", 47, 24)),
        )


def test_track_rejects_audio_on_picture_track():
    audio = TimelineClip(
        clip_id="audio-1",
        media_kind=MediaKind.AUDIO,
        media=MediaReference(uri="media/dialogue.wav"),
        start_frame=0,
        duration_frames=48,
    )
    with pytest.raises(ValidationError, match="cannot contain audio"):
        TimelineTrack(track_id="picture", kind=TrackKind.VIDEO, clips=(audio,))


def test_transition_must_reference_adjacent_clips_on_same_track():
    tracks = (TimelineTrack(
        track_id="picture",
        kind=TrackKind.VIDEO,
        clips=(clip("shot-1", 0), clip("shot-2", 24)),
    ),)
    transition = TimelineTransition(
        transition_id="transition-1",
        track_id="picture",
        from_clip_id="shot-1",
        to_clip_id="shot-2",
        kind=TransitionKind.DISSOLVE,
        duration_frames=12,
    )
    assert timeline(*tracks, transitions=(transition,)).transitions == (transition,)

    invalid = transition.model_copy(update={"to_clip_id": "missing"})
    with pytest.raises(ValidationError, match="unknown clip"):
        timeline(*tracks, transitions=(invalid,))


def test_media_reference_requires_asset_or_uri():
    with pytest.raises(ValidationError, match="requires asset_version_id or uri"):
        MediaReference()


def test_clip_ids_are_globally_unique():
    with pytest.raises(ValidationError, match="globally unique"):
        timeline(
            TimelineTrack(track_id="picture", kind=TrackKind.VIDEO, clips=(clip("same", 0),)),
            TimelineTrack(track_id="picture-2", kind=TrackKind.VIDEO, clips=(clip("same", 0),)),
        )
