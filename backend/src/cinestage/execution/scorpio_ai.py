"""Reserved integration boundary for the Scorpio AI API.

No endpoint paths, payload fields, authentication scheme or response shape are
assumed here. Those must be implemented from the vendor's official API contract.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .providers import ProviderStatus, ProviderSubmission


class ScorpioAIConfigurationError(RuntimeError):
    """The Scorpio AI adapter is not safely configured."""


class ScorpioAIIntegrationPending(RuntimeError):
    """The vendor API contract/transport has not yet been implemented."""


@dataclass(frozen=True)
class ScorpioAIConfig:
    base_url: str | None = None
    api_key: str | None = None
    model_id: str = "scorpio-ai-unconfigured"
    enabled: bool = False
    timeout_seconds: float = 60.0

    @classmethod
    def from_env(cls) -> "ScorpioAIConfig":
        enabled = os.getenv("CINESTAGE_SCORPIO_AI_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
        return cls(
            base_url=os.getenv("SCORPIO_AI_API_BASE_URL"),
            api_key=os.getenv("SCORPIO_AI_API_KEY"),
            model_id=os.getenv("SCORPIO_AI_MODEL_ID", "scorpio-ai-unconfigured"),
            enabled=enabled,
            timeout_seconds=float(os.getenv("SCORPIO_AI_TIMEOUT_SECONDS", "60")),
        )


class ScorpioAITransport(Protocol):
    """Future transport seam; implement only after the official API contract is supplied."""

    def submit(self, *, config: ScorpioAIConfig, route: str, prompt_package: dict[str, Any],
               idempotency_key: str) -> ProviderSubmission: ...

    def poll(self, *, config: ScorpioAIConfig, provider_job_id: str) -> ProviderStatus: ...

    def cancel(self, *, config: ScorpioAIConfig, provider_job_id: str) -> None: ...


class ScorpioAIProvider:
    """Fail-closed placeholder. It never guesses API routes or sends credentials."""

    provider_id = "scorpio_ai"

    def __init__(self, config: ScorpioAIConfig | None = None,
                 transport: ScorpioAITransport | None = None):
        self.config = config or ScorpioAIConfig.from_env()
        self.model_id = self.config.model_id
        self.transport = transport
        if self.config.timeout_seconds <= 0:
            raise ScorpioAIConfigurationError("SCORPIO_AI_TIMEOUT_SECONDS must be positive")
        if self.config.enabled:
            if not self.config.base_url or not self.config.api_key:
                raise ScorpioAIConfigurationError(
                    "Scorpio AI is enabled but SCORPIO_AI_API_BASE_URL or SCORPIO_AI_API_KEY is missing"
                )
            if self.transport is None:
                raise ScorpioAIIntegrationPending(
                    "Scorpio AI credentials are configured, but its official API contract "
                    "has not been implemented; no request was sent"
                )

    def _require_ready(self) -> ScorpioAITransport:
        if not self.config.enabled:
            raise ScorpioAIConfigurationError(
                "Scorpio AI adapter is disabled; set CINESTAGE_SCORPIO_AI_ENABLED=true to enable it"
            )
        if self.transport is None:
            raise ScorpioAIIntegrationPending("Scorpio AI transport is not implemented")
        return self.transport

    def submit(self, *, route: str, prompt_package: dict[str, Any],
               idempotency_key: str) -> ProviderSubmission:
        return self._require_ready().submit(config=self.config, route=route,
            prompt_package=prompt_package, idempotency_key=idempotency_key)

    def poll(self, provider_job_id: str) -> ProviderStatus:
        return self._require_ready().poll(config=self.config, provider_job_id=provider_job_id)

    def cancel(self, provider_job_id: str) -> None:
        self._require_ready().cancel(config=self.config, provider_job_id=provider_job_id)
