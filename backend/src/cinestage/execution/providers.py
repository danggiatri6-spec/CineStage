"""Provider adapter contracts, capability registry, and vendor-neutral Scorpio AI seam.

No vendor endpoint, payload shape, or authentication scheme is assumed here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Literal, Mapping

from cinestage.director.compiler_models import ProviderCapabilities


@dataclass(frozen=True)
class ProviderSubmission:
    provider_job_id: str
    estimated_cost: float | None = None


@dataclass(frozen=True)
class ProviderStatus:
    state: Literal["queued", "running", "succeeded", "failed"]
    output: dict[str, Any] | None = None
    error: str | None = None
    actual_cost: float | None = None


class GenerationProvider(Protocol):
    provider_id: str
    model_id: str

    def submit(self, *, route: str, prompt_package: dict[str, Any],
               idempotency_key: str) -> ProviderSubmission: ...
    def poll(self, provider_job_id: str) -> ProviderStatus: ...
    def cancel(self, provider_job_id: str) -> None: ...


class ProviderConfigurationError(ValueError):
    """Provider is registered but cannot be used with the current configuration."""


class ProviderRegistry(dict[str, GenerationProvider]):
    """Execution-compatible provider map with immutable capability declarations."""

    def __init__(self) -> None:
        super().__init__()
        self._capabilities: dict[tuple[str, str], ProviderCapabilities] = {}

    def register(self, provider: GenerationProvider,
                 capabilities: ProviderCapabilities) -> None:
        if provider.provider_id != capabilities.provider_id:
            raise ValueError("provider ID does not match its capability declaration")
        if provider.model_id != capabilities.model_id:
            raise ValueError("model ID does not match its capability declaration")
        key = (provider.provider_id, provider.model_id)
        if key in self._capabilities:
            raise ValueError(f"provider/model already registered: {key[0]}/{key[1]}")
        self[provider.provider_id] = provider
        self._capabilities[key] = capabilities

    def capabilities_for(self, provider_id: str, model_id: str) -> ProviderCapabilities:
        try:
            return self._capabilities[(provider_id, model_id)]
        except KeyError as exc:
            raise KeyError(f"no capability declaration for {provider_id}/{model_id}") from exc

    def capability_catalogue(self) -> tuple[ProviderCapabilities, ...]:
        return tuple(self._capabilities[key] for key in sorted(self._capabilities))



    def providers_for_route(self, route: str) -> tuple[tuple[GenerationProvider, ProviderCapabilities], ...]:
        """Return registered providers that independently support one generation route.

        A keyframe route never requires a video-capable provider, and a video
        route never requires an image/keyframe provider. Hybrid orchestration
        may query both routes separately and pin the same immutable asset snapshot.
        """
        if route not in {"keyframe", "video"}:
            raise ValueError("route must be keyframe or video")
        matches = []
        for (provider_id, model_id), capabilities in sorted(self._capabilities.items()):
            if route in capabilities.supported_modes:
                provider = self.get(provider_id)
                if provider is not None and provider.model_id == model_id:
                    matches.append((provider, capabilities))
        return tuple(matches)


class ScorpioAITransport(Protocol):
    """Transport implemented only after Scorpio AI supplies its official API contract.

    The transport owns HTTP, authentication, retries, and vendor-specific serialization.
    It must return the normalized CineStage provider result types.
    """

    def submit(self, *, model_id: str, route: str,
               prompt_package: dict[str, Any], idempotency_key: str) -> ProviderSubmission: ...
    def poll(self, *, model_id: str, provider_job_id: str) -> ProviderStatus: ...
    def cancel(self, *, model_id: str, provider_job_id: str) -> None: ...


class ScorpioAIProvider:
    """Scorpio AI adapter seam; no guessed URL, token format, or request fields."""

    provider_id = "scorpio_ai"

    def __init__(self, *, model_id: str, transport: ScorpioAITransport | None = None):
        if not model_id or not model_id.strip():
            raise ValueError("Scorpio AI model_id is required")
        self.model_id = model_id
        self.transport = transport

    def _transport(self) -> ScorpioAITransport:
        if self.transport is None:
            raise ProviderConfigurationError(
                "Scorpio AI transport is not configured; install an adapter based on the official API contract"
            )
        return self.transport

    def submit(self, *, route: str, prompt_package: dict[str, Any],
               idempotency_key: str) -> ProviderSubmission:
        return self._transport().submit(model_id=self.model_id, route=route,
            prompt_package=prompt_package, idempotency_key=idempotency_key)

    def poll(self, provider_job_id: str) -> ProviderStatus:
        return self._transport().poll(model_id=self.model_id, provider_job_id=provider_job_id)

    def cancel(self, provider_job_id: str) -> None:
        self._transport().cancel(model_id=self.model_id, provider_job_id=provider_job_id)


class MockGenerationProvider:
    """Deterministic provider for tests and local integration; performs no network calls."""

    def __init__(self, provider_id: str = "mock", model_id: str = "mock-v1"):
        self.provider_id, self.model_id = provider_id, model_id
        self.submissions: dict[str, dict[str, Any]] = {}
        self.cancelled: set[str] = set()

    def submit(self, *, route: str, prompt_package: dict[str, Any],
               idempotency_key: str) -> ProviderSubmission:
        existing = self.submissions.get(idempotency_key)
        if existing:
            return ProviderSubmission(existing["id"], existing["estimated_cost"])
        provider_job_id = f"mock-{len(self.submissions)+1}"
        self.submissions[idempotency_key] = {
            "id": provider_job_id, "route": route, "prompt_package": prompt_package,
            "status": ProviderStatus("succeeded",
                {"asset_uri": f"mock://generated/{provider_job_id}", "route": route},
                actual_cost=0.0),
            "estimated_cost": 0.0,
        }
        return ProviderSubmission(provider_job_id, 0.0)

    def poll(self, provider_job_id: str) -> ProviderStatus:
        if provider_job_id in self.cancelled:
            return ProviderStatus("failed", error="cancelled")
        for item in self.submissions.values():
            if item["id"] == provider_job_id:
                return item["status"]
        raise KeyError(provider_job_id)

    def cancel(self, provider_job_id: str) -> None:
        self.cancelled.add(provider_job_id)