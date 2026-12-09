"""Time-aligned dialogue and acting data independent of any renderer.

The track is canonical editorial data. Adapters may project its viseme and acting
curves onto CelStudio puppet controls or a provider's supported control inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal


def _require_int(name: str, value: int, *, minimum: int = 0) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def frame_boundary_to_sample(frame: int, fps_num: int, fps_den: int, sample_rate: int) -> int:
    """Map an absolute frame boundary to the nearest audio sample (ties upward)."""
    _require_int("frame", frame)
    _require_int("fps_num", fps_num, minimum=1)
    _require_int("fps_den", fps_den, minimum=1)
    _require_int("sample_rate", sample_rate, minimum=1)
    q, r = divmod(frame * fps_den * sample_rate, fps_num)
    return q + (1 if 2 * r >= fps_num else 0)


def sample_boundary_to_frame(sample: int, fps_num: int, fps_den: int, sample_rate: int) -> int:
    """Map an absolute audio sample boundary to the nearest video frame (ties upward)."""
    _require_int("sample", sample)
    _require_int("fps_num", fps_num, minimum=1)
    _require_int("fps_den", fps_den, minimum=1)
    _require_int("sample_rate", sample_rate, minimum=1)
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
        _require_int("viseme frame", self.frame)
        for name in ("mouth_open", "mouth_w", "mouth_round"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class PhonemeEvent:
    phoneme: str
    start_sample: int
    end_sample: int
    viseme: str

    def __post_init__(self):
        if not isinstance(self.phoneme, str) or not self.phoneme.strip() or not isinstance(self.viseme, str) or not self.viseme.strip():
            raise ValueError("phoneme and viseme labels are required")
        _require_int("phoneme start_sample", self.start_sample)
        _require_int("phoneme end_sample", self.end_sample, minimum=1)
        if self.end_sample <= self.start_sample:
            raise ValueError("phoneme sample interval must be positive")


@dataclass(frozen=True, slots=True)
class ActingCue:
    start_frame: int
    end_frame: int
    kind: Literal["emotion", "gaze", "gesture", "breath", "body_pose"]
    value: str
    intensity: float = 1.0

    def __post_init__(self):
        _require_int("acting start_frame", self.start_frame)
        _require_int("acting end_frame", self.end_frame, minimum=1)
        if self.end_frame <= self.start_frame:
            raise ValueError("acting cue frame interval must be positive")
        if self.kind not in ("emotion", "gaze", "gesture", "breath", "body_pose"):
            raise ValueError("acting cue kind is unsupported")
        if not isinstance(self.value, str) or not self.value.strip():
            raise ValueError("acting cue value/intensity is invalid")
        if isinstance(self.intensity, bool) or not isinstance(self.intensity, (int, float)) or not math.isfinite(self.intensity) or not 0.0 <= self.intensity <= 1.0:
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
        if not isinstance(self.actor_id, str) or not self.actor_id.strip():
            raise ValueError("actor_id is required")
        _require_int("sample_rate", self.sample_rate, minimum=1)
        _require_int("fps_num", self.fps_num, minimum=1)
        _require_int("fps_den", self.fps_den, minimum=1)
        for name in ("phonemes", "visemes", "acting"):
            value = getattr(self, name)
            if not isinstance(value, tuple):
                raise TypeError(f"{name} must be an immutable tuple")
        if any(not isinstance(item, VisemeKeyframe) for item in self.visemes):
            raise TypeError("visemes must contain VisemeKeyframe records")
        if any(not isinstance(item, PhonemeEvent) for item in self.phonemes):
            raise TypeError("phonemes must contain PhonemeEvent records")
        if any(not isinstance(item, ActingCue) for item in self.acting):
            raise TypeError("acting must contain ActingCue records")
        if tuple(sorted(self.visemes, key=lambda item: item.frame)) != self.visemes:
            raise ValueError("viseme keyframes must be ordered by frame")
        if len({item.frame for item in self.visemes}) != len(self.visemes):
            raise ValueError("viseme keyframe frames must be unique")
        if tuple(sorted(self.phonemes, key=lambda item: item.start_sample)) != self.phonemes:
            raise ValueError("phoneme events must be ordered by sample")
        if any(left.end_sample > right.start_sample for left, right in zip(self.phonemes, self.phonemes[1:])):
            raise ValueError("phoneme events must not overlap")
        if tuple(sorted(self.acting, key=lambda item: item.start_frame)) != self.acting:
            raise ValueError("acting cues must be ordered by frame")

    def frame_to_sample(self, frame: int) -> int:
        return frame_boundary_to_sample(frame, self.fps_num, self.fps_den, self.sample_rate)

    def sample_to_frame(self, sample: int) -> int:
        return sample_boundary_to_frame(sample, self.fps_num, self.fps_den, self.sample_rate)

    def viseme_at(self, frame: int) -> tuple[float, float, float] | None:
        """Linearly sample mouth controls at an integer frame; hold endpoint values."""
        _require_int("frame", frame)
        if not self.visemes:
            return None
        if frame <= self.visemes[0].frame:
            first = self.visemes[0]
            return (first.mouth_open, first.mouth_w, first.mouth_round)
        if frame >= self.visemes[-1].frame:
            last = self.visemes[-1]
            return (last.mouth_open, last.mouth_w, last.mouth_round)
        for left, right in zip(self.visemes, self.visemes[1:]):
            if left.frame <= frame <= right.frame:
                if frame == left.frame:
                    return (left.mouth_open, left.mouth_w, left.mouth_round)
                ratio = (frame - left.frame) / (right.frame - left.frame)
                return tuple(
                    getattr(left, field) + (getattr(right, field) - getattr(left, field)) * ratio
                    for field in ("mouth_open", "mouth_w", "mouth_round")
                )
        return None

    def active_phonemes(self, sample: int) -> tuple[PhonemeEvent, ...]:
        _require_int("sample", sample)
        return tuple(item for item in self.phonemes if item.start_sample <= sample < item.end_sample)

    def active_acting_cues(self, frame: int) -> tuple[ActingCue, ...]:
        _require_int("frame", frame)
        return tuple(item for item in self.acting if item.start_frame <= frame < item.end_frame)
