from __future__ import annotations

import pytest

from cinestage.director.compiler_models import ProviderCapabilities
from cinestage.execution.providers import (
    ProviderConfigurationError, ProviderRegistry, ProviderStatus,
    ProviderSubmission, ScorpioAIProvider,
)


class FakeScorpioTransport:
    def __init__(self):
        self.calls = []

    def submit(self, **kwargs):
        self.calls.append(("submit", kwargs))
        return ProviderSubmission("scorpio-job-1", 0.25)

    def poll(self, **kwargs):
        self.calls.append(("poll", kwargs))
        return ProviderStatus("succeeded", {"asset_uri": "https://media.example/result.mp4"})

    def cancel(self, **kwargs):
        self.calls.append(("cancel", kwargs))


def test_provider_registry_checks_model_and_exposes_capabilities():
    registry = ProviderRegistry()
    provider = ScorpioAIProvider(model_id="scorpio-video-v1", transport=FakeScorpioTransport())
    capabilities = ProviderCapabilities(
        provider_id="scorpio_ai", model_id="scorpio-video-v1",
        capability_version="unverified-config-v1",
        supported_modes=("video",),
    )
    registry.register(provider, capabilities)

    assert registry["scorpio_ai"] is provider
    assert registry.capabilities_for("scorpio_ai", "scorpio-video-v1") == capabilities
    assert registry.capability_catalogue() == (capabilities,)
    with pytest.raises(ValueError, match="does not match"):
        registry.register(provider, capabilities.model_copy(update={"model_id": "wrong-model"}))


def test_scorpio_adapter_delegates_normalized_contract_without_assuming_vendor_api():
    transport = FakeScorpioTransport()
    provider = ScorpioAIProvider(model_id="scorpio-video-v1", transport=transport)

    submission = provider.submit(
        route="video", prompt_package={"positive_prompt": "cinematic scene"},
        idempotency_key="idem-1",
    )
    status = provider.poll(submission.provider_job_id)
    provider.cancel(submission.provider_job_id)

    assert submission == ProviderSubmission("scorpio-job-1", 0.25)
    assert status.state == "succeeded"
    assert [call[0] for call in transport.calls] == ["submit", "poll", "cancel"]
    assert transport.calls[0][1]["model_id"] == "scorpio-video-v1"
    assert transport.calls[0][1]["idempotency_key"] == "idem-1"


def test_scorpio_adapter_fails_closed_without_official_transport():
    provider = ScorpioAIProvider(model_id="scorpio-video-v1")
    with pytest.raises(ProviderConfigurationError, match="official API contract"):
        provider.submit(route="video", prompt_package={}, idempotency_key="idem-1")


def test_execution_service_rejects_unregistered_or_stale_provider_capabilities():
    from cinestage.execution.service import ExecutionRejectedError, ExecutionService

    registry = ProviderRegistry()
    provider = ScorpioAIProvider(model_id="scorpio-video-v1", transport=FakeScorpioTransport())
    registry.register(provider, ProviderCapabilities(
        provider_id="scorpio_ai", model_id="scorpio-video-v1",
        capability_version="verified-v1", supported_modes=("video",),
    ))
    service = ExecutionService(store=None, providers=registry)

    package = {
        "provider_id": "scorpio_ai", "model_id": "scorpio-video-v1",
        "capability_version": "verified-v1",
    }
    service._verify_provider_capabilities(package, "video")
    with pytest.raises(ExecutionRejectedError, match="does not support the keyframe"):
        service._verify_provider_capabilities(package, "keyframe")
    with pytest.raises(ExecutionRejectedError, match="stale or untrusted"):
        service._verify_provider_capabilities({**package, "capability_version": "client-invented"}, "video")
