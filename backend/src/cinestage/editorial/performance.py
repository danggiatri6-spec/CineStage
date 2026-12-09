"""Time-aligned dialogue and acting data independent of any renderer.

The track is canonical editorial data. Adapters may project its viseme and acting
curves onto CelStudio puppet controls or a provider's supported control inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


def frame_boundary_to_sample(frame: int, fps_num: int, fps_den: int, sample_rate: int) -> int:
    """Map an absolute frame boundary to the nearest audio sample (ties upward)."""
    if frame < 0 or fps_num <= 0 or fps_den <= 0 or sample_rate <= 0:
        raise ValueError("invalid frame or clock rate")
    q, r = divmod(frame * fps_den * sample_rate, fps_num)
    return q + (1 if 2 * r >= fps_num else 0)


def sample_boundary_to_frame(sample: int, fps_num: int, fps_den: int, sample_rate: int) -> int:
    """Map an absolute audio sample boundary to the nearest video frame (ties upward)."""
    if sample < 0 or fps_num <= 0 or fps_den <= 0 or sample_rate <= 0:
        raise ValueError("invalid sample or clock rate")
    numerator = sample * fps_num
    denominator = sample_rate * fps_den
    q, r = divmod(numerator, denominator)
    return q + (1 if 2 * r >= denominator else 0)


@dataclass(frozen=True, slots=True)
class VisemeKeyframe:
    frame: int
    mouth_open: float
    mouth_w: float
    mouth_round: float

    def __post_init__(self):
        if self.frame < 0:
            raise ValueError("viseme frame must be non-negative")
        for name in ("mouth_open", "mouth_w", "mouth_round"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class PhonemeEvent:
    phoneme: str
    start_sample: int
    end_sample: int
    viseme: str

    def __post_init__(self):
        if not self.phoneme.strip() or not self.viseme.strip():
            raise ValueError("phoneme and viseme labels are required")
        if self.start_sample < 0 or self.end_sample <= self.start_sample:
            raise ValueError("phoneme sample interval must be positive")


@dataclass(frozen=True, slots=True)
class ActingCue:
    start_frame: int
    end_frame: int
    kind: Literal["emotion", "gaze", "gesture", "breath", "body_pose"]
    value: str
    intensity: float = 1.0

    def __post_init__(self):
        if self.start_frame < 0 or self.end_frame <= self.start_frame:
            raise ValueError("acting cue frame interval must be positive")
        if not self.value.strip() or not 0.0 <= self.intensity <= 1.0:
            raise ValueError("acting cue value/intensity is invalid")


@dataclass(frozen=True, slots=True)
class PerformanceTrack:
    """One actor's synchronized voice, mouth, gaze, emotion and body acting."""
    actor_id: str
    sample_rate: int
    fps_num: int
    fps_den: int = 1
    phonemes: tuple[PhonemeEvent, ...] = ()
    visemes: tuple[VisemeKeyframe, ...] = ()
    acting: tuple[ActingCue, ...] = ()

    def __post_init__(self):
        if not self.actor_id.strip():
            raise ValueError("actor_id is required")
        if self.sample_rate <= 0 or self.fps_num <= 0 or self.fps_den <= 0:
            raise ValueError("performance track clocks must be positive")
        if tuple(sorted(self.visemes, key=lambda item: item.frame)) != self.visemes:
            raise ValueError("viseme keyframes must be ordered by frame")
        if tuple(sorted(self.phonemes, key=lambda item: item.start_sample)) != self.phonemes:
            raise ValueError("phoneme events must be ordered by sample")
        if tuple(sorted(self.acting, key=lambda item: item.start_frame)) != self.acting:
            raise ValueError("acting cues must be ordered by frame")

    def frame_to_sample(self, frame: int) -> int:
        return frame_boundary_to_sample(frame, self.fps_num, self.fps_den, self.sample_rate)

    def sample_to_frame(self, sample: int) -> int:
        return sample_boundary_to_frame(sample, self.fps_num, self.fps_den, self.sample_rate)
