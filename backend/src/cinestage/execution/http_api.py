"""Authenticated HTTP routes for Director Execution.

Identity is always injected by the server-installed authenticator. Request bodies
never accept user, tenant, or project identifiers.
"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .principal import ExecutionPrincipal, require_execution_principal
from .service import AuthorizationError, ExecutionRejectedError
from .store import JobConflictError, JobNotFoundError

router = APIRouter(prefix="/api/v1/execution", tags=["execution"])


class AuthorizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    execution_plan: dict[str, Any]
    revision_id: str = Field(min_length=1)
    route: str = Field(min_length=1)
    ttl_seconds: int = Field(default=300, ge=1, le=900)


class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    execution_plan: dict[str, Any]
    revision_id: str = Field(min_length=1)
    receipt: str = Field(min_length=1)
    route: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)
    max_attempts: int = Field(default=3, ge=1, le=10)


def _dependencies(request: Request):
    service = getattr(request.app.state, "execution_service", None)
    revisions = getattr(request.app.state, "revision_store", None)
    if service is None or revisions is None:
        raise HTTPException(status_code=503, detail="execution services are not configured")
    # Asset services may be configured before or after the execution service.
    media_resolver = getattr(request.app.state, "provider_media_resolver", None)
    if media_resolver is not None:
        service.media_resolver = media_resolver
    return service, revisions


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, AuthorizationError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ExecutionRejectedError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, JobNotFoundError):
        return HTTPException(status_code=404, detail="execution job not found")
    if isinstance(exc, JobConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    raise exc


@router.post("/authorizations")
def issue_authorization(payload: AuthorizationRequest, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, revisions = _dependencies(request)
    try:
        return service.issue_authorization(payload.execution_plan,
            revision_store=revisions, revision_id=payload.revision_id,
            route=payload.route, ttl_seconds=payload.ttl_seconds, principal=principal)
    except (AuthorizationError, ExecutionRejectedError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc


@router.post("/jobs", status_code=202)
def create_job(payload: CreateJobRequest, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, revisions = _dependencies(request)
    try:
        job, created = service.create_authorized_job(payload.execution_plan,
            revision_store=revisions, revision_id=payload.revision_id,
            principal=principal, receipt=payload.receipt, route=payload.route,
            idempotency_key=payload.idempotency_key, max_attempts=payload.max_attempts)
        return {"created": created, "job": job.model_dump(mode="json")}
    except (AuthorizationError, ExecutionRejectedError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc


@router.get("/jobs")
def list_jobs(request: Request, limit: int = 100,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, _ = _dependencies(request)
    try:
        return [job.model_dump(mode="json") for job in service.list_jobs(principal=principal, limit=limit)]
    except (AuthorizationError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, _ = _dependencies(request)
    try:
        return service.get_job(job_id, principal=principal).model_dump(mode="json")
    except (AuthorizationError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc


@router.get("/jobs/{job_id}/events")
def list_job_events(job_id: str, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, _ = _dependencies(request)
    try:
        return service.list_job_events(job_id, principal=principal)
    except (AuthorizationError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, _ = _dependencies(request)
    try:
        return service.cancel_job(job_id, principal=principal).model_dump(mode="json")
    except (AuthorizationError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc
