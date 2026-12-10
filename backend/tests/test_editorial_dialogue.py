import pytest
from pydantic import ValidationError

from cinestage.editorial.dialogue import (
    ActingDelivery, ActingDirection, AlignmentStatus, DialogueLine, EmphasisSpan,
    SpeechAlignment, SpeechProviderCapabilities, SpeechTake, VoiceProfile,
    negotiate_speech_capabilities,
)


def _voice(**overrides):
    values = dict(profile_id='voice-1', character_id='hero', locale='zh-CN', voice_brief='Warm, grounded mid-range voice')
    values.update(overrides)
    return VoiceProfile(**values)


def _line(**overrides):
    values = dict(line_id='line-1', character_id='hero', text='我们必须完成这场戏。', locale='zh-CN', voice_profile_id='voice-1', start_frame=0, end_frame=96)
    values.update(overrides)
    return DialogueLine(**values)


def test_dialogue_line_rejects_invalid_frame_range_and_emphasis():
    with pytest.raises(ValidationError):
        _line(end_frame=0)
    with pytest.raises(ValidationError):
        _line(acting=ActingDirection(emphasis=(EmphasisSpan(start_char=0, end_char=99),)))


def test_voice_profile_requires_complete_provider_binding():
    with pytest.raises(ValidationError):
        _voice(provider_id='provider-a')


def test_speech_take_requires_valid_ordered_alignment_bound_to_duration():
    base = dict(take_id='take-1', line_id='line-1', media_uri='asset://speech/take-1.wav', content_sha256='a' * 64, duration_samples=48000, sample_rate=48000, channels=1, voice_profile_revision=1)
    take = SpeechTake(**base, alignment_status=AlignmentStatus.PROVIDER_SUPPLIED, alignment=(SpeechAlignment(start_sample=0, end_sample=12000, label='AA'), SpeechAlignment(start_sample=12000, end_sample=24000, label='SIL')))
    assert take.alignment[-1].end_sample == 24000
    with pytest.raises(ValidationError):
        SpeechTake(**base, alignment_status=AlignmentStatus.PROVIDER_SUPPLIED, alignment=(SpeechAlignment(start_sample=0, end_sample=50000, label='AA'),))
    with pytest.raises(ValidationError):
        SpeechTake(**base, alignment_status=AlignmentStatus.UNAVAILABLE, alignment=(SpeechAlignment(start_sample=0, end_sample=100, label='AA'),))


def test_capability_negotiation_blocks_locale_but_reports_optional_controls():
    line = _line(acting=ActingDirection(emotion='fear', delivery=ActingDelivery.WHISPER, pace=1.2, pitch_intent='lower'))
    capabilities = SpeechProviderCapabilities(provider_id='provider-a', locales=('en-US',), acting_controls=('pace',), max_text_characters=100)
    decision = negotiate_speech_capabilities(line, _voice(), capabilities)
    assert not decision.accepted
    assert 'locale_not_supported:zh-CN' in decision.blocked_reasons
    assert decision.supported == ('pace',)
    assert decision.omitted == ('delivery', 'emotion', 'pitch')


def test_capability_negotiation_accepts_only_explicitly_supported_locale_and_voice():
    voice = _voice(provider_id='provider-a', provider_voice_id='voice-x')
    capabilities = SpeechProviderCapabilities(provider_id='provider-a', locales=('zh-CN',), supports_voice_selection=True)
    decision = negotiate_speech_capabilities(_line(), voice, capabilities)
    assert decision.accepted
    assert decision.blocked_reasons == ()


def test_provider_voice_binding_fails_closed_when_voice_selection_missing():
    voice = _voice(provider_id='provider-a', provider_voice_id='voice-x')
    capabilities = SpeechProviderCapabilities(provider_id='provider-a', locales=('zh-CN',))
    decision = negotiate_speech_capabilities(_line(), voice, capabilities)
    assert not decision.accepted
    assert 'provider_voice_binding_not_supported' in decision.blocked_reasons