import pytest

from cinestage.execution.scorpio_ai import (
    ScorpioAIConfig, ScorpioAIConfigurationError, ScorpioAIIntegrationPending,
    ScorpioAIProvider,
)
from cinestage.execution.providers import ProviderStatus, ProviderSubmission


class FakeTransport:
    def __init__(self):
        self.calls = []

    def submit(self, **kwargs):
        self.calls.append(("submit", kwargs))
        return ProviderSubmission("scorpio-job-1", estimated_cost=0.12)

    def poll(self, **kwargs):
        self.calls.append(("poll", kwargs))
        return ProviderStatus("succeeded", output={"asset_uri": "mock://scorpio/result"}, actual_cost=0.1)

    def cancel(self, **kwargs):
        self.calls.append(("cancel", kwargs))


def test_scorpio_adapter_is_disabled_by_default_and_fails_closed():
    provider = ScorpioAIProvider(ScorpioAIConfig())
    with pytest.raises(ScorpioAIConfigurationError):
        provider.submit(route="video", prompt_package={}, idempotency_key="k")


def test_enabled_adapter_requires_credentials():
    with pytest.raises(ScorpioAIConfigurationError):
        ScorpioAIProvider(ScorpioAIConfig(enabled=True, base_url="https://example.invalid"))


def test_enabled_adapter_without_official_transport_does_not_guess_api():
    with pytest.raises(ScorpioAIIntegrationPending):
        ScorpioAIProvider(ScorpioAIConfig(
            enabled=True, base_url="https://api.example.invalid", api_key="not-a-real-secret"
        ))


def test_transport_seam_normalizes_calls_without_assuming_vendor_wire_format():
    transport = FakeTransport()
    config = ScorpioAIConfig(
        enabled=True, base_url="https://api.example.invalid",
        api_key="test-secret", model_id="scorpio-video-v1"
    )
    provider = ScorpioAIProvider(config, transport)
    submission = provider.submit(route="video", prompt_package={"prompt": "scene"},
        idempotency_key="job-key")
    status = provider.poll(submission.provider_job_id)
    provider.cancel(submission.provider_job_id)
    assert submission.provider_job_id == "scorpio-job-1"
    assert status.state == "succeeded"
    assert [call[0] for call in transport.calls] == ["submit", "poll", "cancel"]
    # The adapter passes config to a transport seam; it does not log or persist secrets.
    assert transport.calls[0][1]["config"].api_key == "test-secret"
