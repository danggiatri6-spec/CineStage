"""Authorization-gated creation and execution of compiled Director routes."""
from __future__ import annotations
from typing import Any
from .store import JobStore
from .providers import GenerationProvider
from .models import ExecutionJob

class AuthorizationError(PermissionError): pass
class ExecutionRejectedError(ValueError): pass

class ExecutionService:
    def __init__(self, store: JobStore, providers: dict[str, GenerationProvider]):
        self.store, self.providers = store, providers

    def create_job(self, execution_plan: dict[str, Any], *, route: str, idempotency_key: str,
                   user_authorized: bool, max_attempts: int = 3) -> tuple[ExecutionJob, bool]:
        if user_authorized is not True:
            raise AuthorizationError("explicit user authorization is required before creating a generation job")
        if execution_plan.get("compilation_blocked"):
            raise ExecutionRejectedError("director compilation is blocked")
        if execution_plan.get("requires_director_review"):
            raise ExecutionRejectedError("director review is required before execution")
        routes = execution_plan.get("routes") or []
        selected = next((r for r in routes if r.get("route") == route), None)
        if selected is None or not selected.get("enabled") or not selected.get("prompt_package"):
            raise ExecutionRejectedError(f"route {route!r} is not enabled with a prompt package")
        package = selected["prompt_package"]
        provider_id, model_id = package.get("provider_id"), package.get("model_id")
        if not provider_id or not model_id: raise ExecutionRejectedError("prompt package is missing provider/model identity")
        if provider_id not in self.providers: raise ExecutionRejectedError(f"provider {provider_id!r} is not registered")
        provider = self.providers[provider_id]
        if provider.model_id != model_id: raise ExecutionRejectedError("registered provider model does not match compiled prompt package")
        snapshot = {"execution_plan": execution_plan, "route": route, "prompt_package": package}
        return self.store.create_job(idempotency_key=idempotency_key, route=route,
            provider_id=provider_id, model_id=model_id, input_snapshot=snapshot,
            max_attempts=max_attempts)

    def run_one(self, worker_id: str, *, lease_seconds: int = 120) -> ExecutionJob | None:
        job = self.store.claim_next(worker_id, lease_seconds)
        if job is None: return None
        provider = self.providers.get(job.provider_id)
        try:
            if not job.provider_job_id:
                submission = provider.submit(route=job.route,
                    prompt_package=job.input_snapshot["prompt_package"],
                    idempotency_key=job.idempotency_key)
                provider_job_id = submission.provider_job_id
            else:
                provider_job_id = job.provider_job_id
            status = provider.poll(provider_job_id)
            if status.state in ("queued", "running"):
                return self.store.finish_attempt(job.job_id,worker_id,success=False,
                    provider_job_id=provider_job_id,error="provider job still running; poll again",
                    retry_delay_seconds=5)
            if status.state == "succeeded":
                return self.store.finish_attempt(job.job_id,worker_id,success=True,
                    provider_job_id=provider_job_id,output=status.output,actual_cost=status.actual_cost)
            return self.store.finish_attempt(job.job_id,worker_id,success=False,
                provider_job_id=provider_job_id,error=status.error or "provider failed",
                actual_cost=status.actual_cost)
        except Exception as exc:
            return self.store.finish_attempt(job.job_id,worker_id,success=False,
                error=f"{type(exc).__name__}: {exc}")
