"""Provider adapter contract. Adapters never receive implicit user authorization."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Protocol, Literal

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
    def submit(self, *, route: str, prompt_package: dict[str, Any], idempotency_key: str) -> ProviderSubmission: ...
    def poll(self, provider_job_id: str) -> ProviderStatus: ...
    def cancel(self, provider_job_id: str) -> None: ...

class MockGenerationProvider:
    """Deterministic provider for tests and local integration; performs no network calls."""
    def __init__(self, provider_id: str = "mock", model_id: str = "mock-v1"):
        self.provider_id, self.model_id = provider_id, model_id
        self.submissions: dict[str, dict[str, Any]] = {}
        self.cancelled: set[str] = set()

    def submit(self, *, route: str, prompt_package: dict[str, Any], idempotency_key: str) -> ProviderSubmission:
        existing = self.submissions.get(idempotency_key)
        if existing: return ProviderSubmission(existing["id"], existing["estimated_cost"])
        provider_job_id = f"mock-{len(self.submissions)+1}"
        self.submissions[idempotency_key] = {"id": provider_job_id, "route": route,
            "prompt_package": prompt_package, "status": ProviderStatus("succeeded",
                {"asset_uri": f"mock://generated/{provider_job_id}", "route": route}, actual_cost=0.0),
            "estimated_cost": 0.0}
        return ProviderSubmission(provider_job_id, 0.0)

    def poll(self, provider_job_id: str) -> ProviderStatus:
        if provider_job_id in self.cancelled: return ProviderStatus("failed", error="cancelled")
        for item in self.submissions.values():
            if item["id"] == provider_job_id: return item["status"]
        raise KeyError(provider_job_id)

    def cancel(self, provider_job_id: str) -> None: self.cancelled.add(provider_job_id)
