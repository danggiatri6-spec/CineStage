"""Provider-neutral speech generation orchestration.

Concrete provider adapters implement SpeechProvider using a verified API contract.
This module owns validation and result acceptance, not network transport or secrets.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable
from urllib.parse import urlsplit

from cinestage.editorial.dialogue import (
    DialogueLine, SpeechProviderCapabilities, SpeechTake, VoiceProfile,
    negotiate_speech_capabilities,
)


class SpeechGenerationError(RuntimeError):
    """Base error for a rejected or failed speech generation request."""


class SpeechCapabilityError(SpeechGenerationError):
    def __init__(self, reasons: tuple[str, ...], omitted: tuple[str, ...] = ()):
        self.reasons = reasons
        self.omitted = omitted
        super().__init__("speech request blocked: " + ", ".join(reasons))


class SpeechProviderResultError(SpeechGenerationError):
    """Provider returned a take that does not match the submitted request."""


@runtime_checkable
class SpeechProvider(Protocol):
    """Adapter contract. Implementations must use their provider verified contract."""

    @property
    def capabilities(self) -> SpeechProviderCapabilities: ...

    async def synthesize(
        self, line: DialogueLine, voice: VoiceProfile, *, idempotency_key: str
    ) -> SpeechTake: ...


async def generate_dialogue_take(
    provider: SpeechProvider,
    line: DialogueLine,
    voice: VoiceProfile,
    *,
    idempotency_key: str,
    required_controls: tuple[str, ...] = (),
) -> SpeechTake:
    """Negotiate, synthesize, and validate an unapproved immutable speech take."""
    if not idempotency_key.strip():
        raise ValueError("idempotency_key must not be blank")
    if line.voice_profile_id != voice.profile_id:
        raise SpeechGenerationError("dialogue line references a different voice profile")
    if line.character_id != voice.character_id:
        raise SpeechGenerationError("dialogue speaker does not match voice profile character")
    if line.locale != voice.locale:
        raise SpeechGenerationError("dialogue locale does not match voice profile locale")

    capabilities = provider.capabilities
    decision = negotiate_speech_capabilities(line, voice, capabilities)
    blocked = list(decision.blocked_reasons)
    unsupported_required = sorted(set(required_controls) - set(decision.supported))
    blocked.extend(f"required_control_not_supported:{name}" for name in unsupported_required)
    if blocked:
        raise SpeechCapabilityError(tuple(blocked), decision.omitted)

    take = await provider.synthesize(line, voice, idempotency_key=idempotency_key)
    if take.line_id != line.line_id:
        raise SpeechProviderResultError("provider take line_id does not match request")
    if take.voice_profile_revision != voice.revision:
        raise SpeechProviderResultError("provider take voice profile revision does not match request")
    if take.provider_id != capabilities.provider_id:
        raise SpeechProviderResultError("provider take provider_id does not match adapter capabilities")
    if capabilities.output_sample_rates and take.sample_rate not in capabilities.output_sample_rates:
        raise SpeechProviderResultError("provider take sample_rate was not declared by adapter capabilities")
    parsed_uri = urlsplit(take.media_uri)
    if parsed_uri.scheme == "https":
        if not parsed_uri.hostname or parsed_uri.username is not None or parsed_uri.password is not None:
            raise SpeechProviderResultError("provider media URI must be a valid HTTPS URL without userinfo")
    elif parsed_uri.scheme == "asset":
        if not parsed_uri.netloc or not parsed_uri.path or any(part in {".", ".."} for part in parsed_uri.path.split("/")):
            raise SpeechProviderResultError("provider media asset URI is malformed")
    else:
        raise SpeechProviderResultError("provider media URI must use HTTPS or an asset URI")
    if take.review_status.value != "needs_review":
        raise SpeechProviderResultError("generated takes must enter review as needs_review")
    return take
