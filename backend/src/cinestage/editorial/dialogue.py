"""Provider-neutral dialogue, voice-profile, and speech-take contracts.

These records describe creative intent and immutable generated/imported takes.
They do not call a TTS provider or infer speech alignment.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DialogueModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ActingDelivery(str, Enum):
    NEUTRAL = "neutral"
    WHISPER = "whisper"
    SHOUT = "shout"
    CRYING = "crying"
    LAUGHING = "laughing"
    BREATHLESS = "breathless"


class AlignmentStatus(str, Enum):
    UNAVAILABLE = "unavailable"
    PENDING = "pending"
    PROVIDER_SUPPLIED = "provider_supplied"
    FORCED = "forced"
    MANUAL = "manual"


class TakeReviewStatus(str, Enum):
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class EmphasisSpan(DialogueModel):
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    intensity: float = Field(default=1.0, ge=0.0, le=2.0)

    @model_validator(mode="after")
    def validate_span(self):
        if self.end_char <= self.start_char:
            raise ValueError("emphasis span end must exceed start")
        return self


class ActingDirection(DialogueModel):
    emotion: str | None = None
    delivery: ActingDelivery = ActingDelivery.NEUTRAL
    pace: float | None = Field(default=None, gt=0.0, le=3.0)
    pitch_intent: str | None = None
    emphasis: tuple[EmphasisSpan, ...] = ()
    pause_after_ms: int = Field(default=0, ge=0, le=30000)
    pronunciation_hints: tuple[str, ...] = ()


class VoiceProfile(DialogueModel):
    profile_id: str
    character_id: str
    revision: int = Field(default=1, ge=1)
    locale: str = Field(min_length=2, max_length=32)
    voice_brief: str = Field(min_length=1, max_length=2000)
    provider_id: str | None = None
    provider_voice_id: str | None = None
    pronunciation_dictionary: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_provider_binding(self):
        if (self.provider_id is None) != (self.provider_voice_id is None):
            raise ValueError("provider_id and provider_voice_id must be set together")
        return self


class DialogueLine(DialogueModel):
    line_id: str
    character_id: str
    text: str = Field(min_length=1, max_length=10000)
    locale: str = Field(min_length=2, max_length=32)
    voice_profile_id: str
    scene_id: str | None = None
    shot_id: str | None = None
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    acting: ActingDirection = Field(default_factory=ActingDirection)

    @model_validator(mode="after")
    def validate_line(self):
        if self.end_frame <= self.start_frame:
            raise ValueError("dialogue line end_frame must exceed start_frame")
        for span in self.acting.emphasis:
            if span.end_char > len(self.text):
                raise ValueError("emphasis span exceeds dialogue text")
        return self


class SpeechAlignment(DialogueModel):
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    label: str = Field(min_length=1, max_length=32)
    phoneme: str | None = Field(default=None, min_length=1, max_length=32)
    viseme: str | None = Field(default=None, min_length=1, max_length=32)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_interval(self):
        if self.end_sample <= self.start_sample:
            raise ValueError("alignment end_sample must exceed start_sample")
        if (self.phoneme is None) != (self.viseme is None):
            raise ValueError("phoneme and viseme labels must be supplied together")
        return self


class SpeechTake(DialogueModel):
    take_id: str
    line_id: str
    media_uri: str = Field(min_length=1, max_length=4096)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    duration_samples: int = Field(gt=0)
    sample_rate: int = Field(gt=0, le=384000)
    channels: int = Field(gt=0, le=32)
    channel_layout: str | None = None
    provider_id: str | None = None
    model_id: str | None = None
    provider_job_id: str | None = None
    voice_profile_revision: int = Field(ge=1)
    alignment_status: AlignmentStatus = AlignmentStatus.UNAVAILABLE
    alignment: tuple[SpeechAlignment, ...] = ()
    review_status: TakeReviewStatus = TakeReviewStatus.NEEDS_REVIEW
    generation_metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_alignment(self):
        ordered = sorted(self.alignment, key=lambda item: (item.start_sample, item.end_sample))
        if tuple(ordered) != self.alignment:
            raise ValueError("alignment entries must be ordered by start_sample")
        previous_end = 0
        for item in self.alignment:
            if item.end_sample > self.duration_samples:
                raise ValueError("alignment exceeds speech take duration")
            if item.start_sample < previous_end:
                raise ValueError("alignment intervals must not overlap")
            previous_end = item.end_sample
        if self.alignment and self.alignment_status == AlignmentStatus.UNAVAILABLE:
            raise ValueError("alignment entries require an explicit alignment_status")
        return self


class SpeechProviderCapabilities(DialogueModel):
    provider_id: str
    locales: tuple[str, ...] = ()
    supports_voice_selection: bool = False
    supports_voice_cloning: bool = False
    acting_controls: tuple[str, ...] = ()
    supports_pronunciation_dictionary: bool = False
    output_sample_rates: tuple[int, ...] = ()
    output_formats: tuple[str, ...] = ()
    alignment_modes: tuple[str, ...] = ()
    supports_streaming: bool = False
    supports_async_jobs: bool = False
    max_text_characters: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_capabilities(self):
        if any(rate <= 0 or rate > 384000 for rate in self.output_sample_rates):
            raise ValueError("output sample rates must be between 1 and 384000")
        if self.supports_voice_cloning and not self.supports_voice_selection:
            raise ValueError("voice cloning capability requires voice selection capability")
        return self


class SpeechCapabilityDecision(DialogueModel):
    accepted: bool
    supported: tuple[str, ...] = ()
    omitted: tuple[str, ...] = ()
    blocked_reasons: tuple[str, ...] = ()


def negotiate_speech_capabilities(
    line: DialogueLine, voice: VoiceProfile, capabilities: SpeechProviderCapabilities
) -> SpeechCapabilityDecision:
    """Fail closed for required locale/voice constraints; report optional omissions."""
    blocked: list[str] = []
    omitted: list[str] = []
    supported: list[str] = []
    if line.locale not in capabilities.locales:
        blocked.append(f"locale_not_supported:{line.locale}")
    if voice.provider_id and voice.provider_id != capabilities.provider_id:
        blocked.append("voice_profile_provider_mismatch")
    if voice.provider_voice_id and not capabilities.supports_voice_selection:
        blocked.append("provider_voice_binding_not_supported")
    if line.acting.emotion:
        if "emotion" in capabilities.acting_controls:
            supported.append("emotion")
        else:
            omitted.append("emotion")
    if line.acting.delivery != ActingDelivery.NEUTRAL:
        if "delivery" in capabilities.acting_controls:
            supported.append("delivery")
        else:
            omitted.append("delivery")
    if line.acting.pace is not None:
        if "pace" in capabilities.acting_controls:
            supported.append("pace")
        else:
            omitted.append("pace")
    if line.acting.pitch_intent:
        if "pitch" in capabilities.acting_controls:
            supported.append("pitch")
        else:
            omitted.append("pitch")
    if voice.pronunciation_dictionary and not capabilities.supports_pronunciation_dictionary:
        omitted.append("pronunciation_dictionary")
    if capabilities.max_text_characters and len(line.text) > capabilities.max_text_characters:
        blocked.append("text_exceeds_provider_limit")
    return SpeechCapabilityDecision(
        accepted=not blocked,
        supported=tuple(sorted(set(supported))),
        omitted=tuple(sorted(set(omitted))),
        blocked_reasons=tuple(blocked),
    )
