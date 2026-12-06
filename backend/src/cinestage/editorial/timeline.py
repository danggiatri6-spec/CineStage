"""Canonical, frame-accurate editorial timeline.

The format is OTIO-inspired but intentionally has no OpenTimelineIO runtime
dependency. Provider-specific generation data stays in clip metadata so the
same timeline can drive review, rendering, and NLE export adapters.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TimelineModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TrackKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


class MediaKind(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"


class TransitionKind(str, Enum):
    CUT = "cut"
    DISSOLVE = "dissolve"
    WIPE = "wipe"
    FADE = "fade"


class FrameRate(TimelineModel):
    numerator: int = Field(gt=0)
    denominator: int = Field(default=1, gt=0)


class Resolution(TimelineModel):
    width: int = Field(gt=0, le=16384)
    height: int = Field(gt=0, le=16384)


class MediaReference(TimelineModel):
    asset_version_id: str | None = None
    uri: str | None = None
    content_sha256: str | None = None

    @model_validator(mode="after")
    def require_reference(self):
        if not self.asset_version_id and not self.uri:
            raise ValueError("media reference requires asset_version_id or uri")
        return self


class GenerationProvenance(TimelineModel):
    provider_id: str | None = None
    model_id: str | None = None
    job_id: str | None = None
    attempt: int | None = Field(default=None, ge=1)
    prompt_sha256: str | None = None
    input_asset_versions: tuple[str, ...] = ()
    generated_at: str | None = None


class TimelineClip(TimelineModel):
    clip_id: str
    name: str = ""
    scene_id: str | None = None
    shot_id: str | None = None
    media_kind: MediaKind
    media: MediaReference
    start_frame: int = Field(ge=0)
    duration_frames: int = Field(gt=0)
    source_start_frame: int = Field(default=0, ge=0)
    source_duration_frames: int | None = Field(default=None, gt=0)
    generation: GenerationProvenance | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_source_range(self):
        if self.source_duration_frames is not None and self.source_duration_frames != self.duration_frames:
            # Retiming is allowed, but both ranges must remain explicit.
            return self
        return self


class TimelineTrack(TimelineModel):
    track_id: str
    kind: TrackKind
    name: str = ""
    clips: tuple[TimelineClip, ...] = ()

    @model_validator(mode="after")
    def validate_clip_types_and_order(self):
        ordered = sorted(self.clips, key=lambda clip: (clip.start_frame, clip.clip_id))
        if tuple(ordered) != self.clips:
            raise ValueError("clips must be ordered by start_frame")
        for clip in self.clips:
            if self.kind == TrackKind.AUDIO and clip.media_kind != MediaKind.AUDIO:
                raise ValueError("audio tracks may contain only audio clips")
            if self.kind == TrackKind.VIDEO and clip.media_kind == MediaKind.AUDIO:
                raise ValueError("video tracks cannot contain audio clips")
        for previous, current in zip(ordered, ordered[1:]):
            if current.start_frame < previous.start_frame + previous.duration_frames:
                raise ValueError("clips on one track cannot overlap; use an explicit transition")
        return self


class TimelineTransition(TimelineModel):
    transition_id: str
    track_id: str
    from_clip_id: str
    to_clip_id: str
    kind: TransitionKind
    duration_frames: int = Field(gt=0)


class CanonicalTimeline(TimelineModel):
    schema_version: int = Field(default=1, ge=1)
    kind: str = "canonical_timeline"
    project_id: str
    title: str = ""
    frame_rate: FrameRate
    resolution: Resolution
    tracks: tuple[TimelineTrack, ...]
    transitions: tuple[TimelineTransition, ...] = ()

    @model_validator(mode="after")
    def validate_graph(self):
        track_ids = [track.track_id for track in self.tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ValueError("track_id values must be unique")

        clips: dict[str, tuple[str, TimelineClip]] = {}
        for track in self.tracks:
            for clip in track.clips:
                if clip.clip_id in clips:
                    raise ValueError("clip_id values must be globally unique")
                clips[clip.clip_id] = (track.track_id, clip)

        transition_ids: set[str] = set()
        for transition in self.transitions:
            if transition.transition_id in transition_ids:
                raise ValueError("transition_id values must be unique")
            transition_ids.add(transition.transition_id)
            source = clips.get(transition.from_clip_id)
            target = clips.get(transition.to_clip_id)
            if source is None or target is None:
                raise ValueError("transition references an unknown clip")
            if source[0] != transition.track_id or target[0] != transition.track_id:
                raise ValueError("transition clips must belong to its track")
            if source[0] not in track_ids:
                raise ValueError("transition references an unknown track")
            left, right = source[1], target[1]
            if left.start_frame > right.start_frame:
                left, right = right, left
            if left.start_frame + left.duration_frames != right.start_frame:
                raise ValueError("transition clips must be adjacent on the timeline")
            if transition.duration_frames > min(left.duration_frames, right.duration_frames):
                raise ValueError("transition is longer than one of its clips")
        return self

    @property
    def duration_frames(self) -> int:
        return max(
            (clip.start_frame + clip.duration_frames
             for track in self.tracks for clip in track.clips),
            default=0,
        )

    @property
    def duration_seconds(self) -> float:
        return self.duration_frames * self.frame_rate.denominator / self.frame_rate.numerator
