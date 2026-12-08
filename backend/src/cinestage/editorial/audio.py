"""Typed, frame-aligned native audio timeline domain models.

This module is deliberately provider- and renderer-neutral. It models editable
audio intent and media placement; it does not invoke FFmpeg or AI services.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AudioModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AudioTrackKind(str, Enum):
    DIALOGUE = "dialogue"
    VOICE_OVER = "voice_over"
    SFX = "sfx"
    AMBIENCE = "ambience"
    MUSIC = "music"
    MASTER_AUTOMATION = "master_automation"


class AudioCueKind(str, Enum):
    DIALOGUE = "dialogue"
    VOICE_OVER = "voice_over"
    SOUND_EFFECT = "sound_effect"
    AMBIENCE = "ambience"
    MUSIC = "music"


class AudioCueStatus(str, Enum):
    PLANNED = "planned"
    GENERATED = "generated"
    SELECTED = "selected"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"


class AudioProvenanceKind(str, Enum):
    IMPORTED = "imported"
    RECORDED = "recorded"
    LIBRARY = "library"
    GENERATED = "generated"


class AudioMediaReference(AudioModel):
    uri: str
    content_sha256: str | None = None
    provenance: AudioProvenanceKind = AudioProvenanceKind.IMPORTED
    provider_id: str | None = None
    model_id: str | None = None
    job_id: str | None = None


class AudioFade(AudioModel):
    duration_frames: int = Field(ge=0)
    curve: str = Field(default="linear", pattern="^(linear|equal_power|ease_in|ease_out)$")


class AudioClip(AudioModel):
    clip_id: str
    cue_id: str | None = None
    media: AudioMediaReference
    timeline_start_frame: int = Field(ge=0)
    source_in_sample: int = Field(default=0, ge=0)
    source_out_sample: int = Field(gt=0)
    sample_rate: int = Field(gt=0, le=384000)
    channels: int = Field(gt=0, le=32)
    channel_layout: str | None = None
    gain_db: float = Field(default=0.0, ge=-96.0, le=24.0)
    pan: float = Field(default=0.0, ge=-1.0, le=1.0)
    fade_in: AudioFade | None = None
    fade_out: AudioFade | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_source_and_fades(self):
        if self.source_out_sample <= self.source_in_sample:
            raise ValueError("source_out_sample must be greater than source_in_sample")
        if self.fade_in and self.fade_out:
            if self.fade_in.duration_frames + self.fade_out.duration_frames > self.duration_frames:
                raise ValueError("combined fades cannot exceed clip duration")
        elif self.fade_in and self.fade_in.duration_frames > self.duration_frames:
            raise ValueError("fade_in cannot exceed clip duration")
        elif self.fade_out and self.fade_out.duration_frames > self.duration_frames:
            raise ValueError("fade_out cannot exceed clip duration")
        return self

    @property
    def sample_count(self) -> int:
        return self.source_out_sample - self.source_in_sample

    @property
    def duration_frames(self) -> int:
        # Placement duration is derived using the audio sample clock and the
        # project FPS by AudioTimeline.duration_frames_for_clip().
        return int(self.metadata.get("duration_frames", 0))


class AudioTrack(AudioModel):
    track_id: str
    kind: AudioTrackKind
    name: str = ""
    gain_db: float = Field(default=0.0, ge=-96.0, le=24.0)
    muted: bool = False
    solo: bool = False
    clips: tuple[AudioClip, ...] = ()

    @model_validator(mode="after")
    def validate_clip_order(self):
        ordered = sorted(self.clips, key=lambda clip: (clip.timeline_start_frame, clip.clip_id))
        if tuple(ordered) != self.clips:
            raise ValueError("audio clips must be ordered by timeline_start_frame")
        if len({clip.clip_id for clip in self.clips}) != len(self.clips):
            raise ValueError("clip_id values must be unique within an audio track")
        return self


class AudioCue(AudioModel):
    cue_id: str
    kind: AudioCueKind
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    text: str | None = None
    sound_description: str | None = None
    character_id: str | None = None
    voice_profile_id: str | None = None
    emotion: str | None = None
    scene_id: str | None = None
    shot_id: str | None = None
    action_event_id: str | None = None
    status: AudioCueStatus = AudioCueStatus.PLANNED
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_interval(self):
        if self.end_frame <= self.start_frame:
            raise ValueError("audio cue end_frame must be greater than start_frame")
        if not self.text and not self.sound_description:
            raise ValueError("audio cue requires text or sound_description")
        return self


class AudioTimeline(AudioModel):
    schema_version: int = Field(default=1, ge=1)
    kind: str = "celstudio_audio_timeline"
    project_id: str
    frame_rate_numerator: int = Field(gt=0)
    frame_rate_denominator: int = Field(default=1, gt=0)
    target_sample_rate: int = Field(default=48000, gt=0, le=384000)
    target_channel_layout: str = "stereo"
    tracks: tuple[AudioTrack, ...] = ()
    cues: tuple[AudioCue, ...] = ()

    @model_validator(mode="after")
    def validate_graph(self):
        track_ids = [track.track_id for track in self.tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ValueError("audio track_id values must be unique")
        clip_ids = [clip.clip_id for track in self.tracks for clip in track.clips]
        if len(clip_ids) != len(set(clip_ids)):
            raise ValueError("audio clip_id values must be globally unique")
        cue_ids = [cue.cue_id for cue in self.cues]
        if len(cue_ids) != len(set(cue_ids)):
            raise ValueError("audio cue_id values must be unique")
        known_cues = set(cue_ids)
        for track in self.tracks:
            for clip in track.clips:
                if clip.cue_id and clip.cue_id not in known_cues:
                    raise ValueError("audio clip references an unknown cue")
        return self

    @property
    def frame_rate(self) -> tuple[int, int]:
        return self.frame_rate_numerator, self.frame_rate_denominator

    def frame_to_sample(self, frame: int, sample_rate: int | None = None) -> int:
        """Map a non-negative project frame to nearest sample, ties upward."""
        if frame < 0:
            raise ValueError("frame must be non-negative")
        rate = sample_rate or self.target_sample_rate
        if rate <= 0:
            raise ValueError("sample_rate must be positive")
        numerator = frame * self.frame_rate_denominator * rate
        denominator = self.frame_rate_numerator
        quotient, remainder = divmod(numerator, denominator)
        return quotient + (1 if remainder * 2 >= denominator else 0)

    def sample_to_frame(self, sample: int, sample_rate: int | None = None) -> int:
        """Map a non-negative sample position to nearest project frame, ties upward."""
        if sample < 0:
            raise ValueError("sample must be non-negative")
        rate = sample_rate or self.target_sample_rate
        if rate <= 0:
            raise ValueError("sample_rate must be positive")
        numerator = sample * self.frame_rate_numerator
        denominator = rate * self.frame_rate_denominator
        quotient, remainder = divmod(numerator, denominator)
        return quotient + (1 if remainder * 2 >= denominator else 0)

    def cue_duration_samples(self, cue: AudioCue, sample_rate: int | None = None) -> int:
        if cue.end_frame <= cue.start_frame:
            raise ValueError("cue end_frame must be greater than start_frame")
        return self.frame_to_sample(cue.end_frame, sample_rate) - self.frame_to_sample(
            cue.start_frame, sample_rate
        )
