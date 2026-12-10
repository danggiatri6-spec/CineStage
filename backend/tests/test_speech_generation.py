import asyncio

import pytest

from cinestage.editorial.dialogue import (
    ActingDirection, SpeechProviderCapabilities, SpeechTake, TakeReviewStatus, VoiceProfile,
)
from cinestage.execution.speech import (
    SpeechCapabilityError, SpeechProviderResultError, generate_dialogue_take,
)
from cinestage.editorial.dialogue import DialogueLine


class FakeSpeechProvider:
    def __init__(self, *, take_override=None, capabilities=None):
        self._capabilities = capabilities or SpeechProviderCapabilities(
            provider_id='fake-tts', locales=('zh-CN',), acting_controls=('emotion', 'delivery', 'pace', 'pitch'),
            supports_voice_selection=True, output_sample_rates=(48000,), output_formats=('wav',),
        )
        self.take_override = take_override
        self.calls = 0

    @property
    def capabilities(self):
        return self._capabilities

    async def synthesize(self, line, voice, *, idempotency_key):
        self.calls += 1
        assert idempotency_key == "request-123"
        if self.take_override is not None:
            return self.take_override
        return SpeechTake(
            take_id='take-1', line_id=line.line_id, media_uri='asset://speech/take-1.wav',
            content_sha256='b' * 64, duration_samples=48000, sample_rate=48000, channels=1,
            provider_id='fake-tts', model_id='fake-model', voice_profile_revision=voice.revision,
            review_status=TakeReviewStatus.NEEDS_REVIEW,
        )


def setup_request():
    voice = VoiceProfile(profile_id='voice-1', character_id='hero', revision=3, locale='zh-CN', voice_brief='Warm voice')
    line = DialogueLine(line_id='line-1', character_id='hero', text='别过来！', locale='zh-CN', voice_profile_id='voice-1', start_frame=0, end_frame=48, acting=ActingDirection(emotion='fear'))
    return line, voice


def test_generate_dialogue_take_calls_provider_and_keeps_take_unapproved():
    line, voice = setup_request()
    provider = FakeSpeechProvider()
    take = asyncio.run(generate_dialogue_take(provider, line, voice, idempotency_key="request-123", required_controls=("emotion",)))
    assert provider.calls == 1
    assert take.line_id == line.line_id
    assert take.review_status == TakeReviewStatus.NEEDS_REVIEW


def test_generation_blocks_unsupported_required_control_before_provider_call():
    line, voice = setup_request()
    provider = FakeSpeechProvider(capabilities=SpeechProviderCapabilities(provider_id='fake-tts', locales=('zh-CN',)))
    with pytest.raises(SpeechCapabilityError, match="required_control_not_supported:emotion"):
        asyncio.run(generate_dialogue_take(provider, line, voice, idempotency_key="request-123", required_controls=("emotion",)))
    assert provider.calls == 0


def test_generation_rejects_provider_result_for_wrong_line():
    line, voice = setup_request()
    wrong_take = SpeechTake(
        take_id='take-x', line_id='other-line', media_uri='asset://speech/take-x.wav',
        content_sha256='c' * 64, duration_samples=48000, sample_rate=48000, channels=1,
        provider_id='fake-tts', voice_profile_revision=3,
    )
    provider = FakeSpeechProvider(take_override=wrong_take)
    with pytest.raises(SpeechProviderResultError, match="line_id"):
        asyncio.run(generate_dialogue_take(provider, line, voice, idempotency_key="request-123"))


def test_generation_rejects_approved_provider_take_without_review():
    line, voice = setup_request()
    approved_take = SpeechTake(
        take_id='take-x', line_id='line-1', media_uri='asset://speech/take-x.wav',
        content_sha256='d' * 64, duration_samples=48000, sample_rate=48000, channels=1,
        provider_id='fake-tts', voice_profile_revision=3, review_status=TakeReviewStatus.APPROVED,
    )
    provider = FakeSpeechProvider(take_override=approved_take)
    with pytest.raises(SpeechProviderResultError, match="needs_review"):
        asyncio.run(generate_dialogue_take(provider, line, voice, idempotency_key="request-123"))


def test_generation_requires_matching_character_and_voice_profile():
    line, voice = setup_request()
    provider = FakeSpeechProvider()
    with pytest.raises(Exception, match="different voice profile"):
        asyncio.run(generate_dialogue_take(provider, line.model_copy(update={"voice_profile_id": "other"}), voice, idempotency_key="request-123"))
    assert provider.calls == 0



def test_generation_rejects_undeclared_output_sample_rate():
    line, voice = setup_request()
    wrong_take = SpeechTake(
        take_id='take-rate', line_id='line-1', media_uri='asset://speech/take-rate.wav',
        content_sha256='e' * 64, duration_samples=48000, sample_rate=44100, channels=1,
        provider_id='fake-tts', voice_profile_revision=3,
    )
    provider = FakeSpeechProvider(take_override=wrong_take)
    with pytest.raises(SpeechProviderResultError, match="sample_rate"):
        asyncio.run(generate_dialogue_take(provider, line, voice, idempotency_key="request-123"))


def test_generation_rejects_unsafe_media_uri():
    line, voice = setup_request()
    unsafe_take = SpeechTake(
        take_id='take-uri', line_id='line-1', media_uri='file:///etc/passwd',
        content_sha256='f' * 64, duration_samples=48000, sample_rate=48000, channels=1,
        provider_id='fake-tts', voice_profile_revision=3,
    )
    provider = FakeSpeechProvider(take_override=unsafe_take)
    with pytest.raises(SpeechProviderResultError, match="HTTPS or an asset URI"):
        asyncio.run(generate_dialogue_take(provider, line, voice, idempotency_key="request-123"))


def test_generation_rejects_locale_mismatch_before_provider_call():
    line, voice = setup_request()
    provider = FakeSpeechProvider()
    with pytest.raises(Exception, match="locale does not match"):
        asyncio.run(generate_dialogue_take(provider, line, voice.model_copy(update={"locale": "en-US"}), idempotency_key="request-123"))
    assert provider.calls == 0
