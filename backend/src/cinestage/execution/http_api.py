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
    asset_manifest_revision: int | None = Field(default=None, ge=1)


class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    execution_plan: dict[str, Any]
    revision_id: str = Field(min_length=1)
    receipt: str = Field(min_length=1)
    route: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)
    max_attempts: int = Field(default=3, ge=1, le=10)
    asset_manifest_revision: int | None = Field(default=None, ge=1)


def _dependencies(request: Request):
    service = getattr(request.app.state, "execution_service", None)
    revisions = getattr(request.app.state, "revision_store", None)
    if service is None or revisions is None:
        raise HTTPException(status_code=503, detail="execution services are not configured")
    # Asset services may be configured before or after the execution service.
    media_resolver = getattr(request.app.state, "provider_media_resolver", None)
    if media_resolver is not None:
        service.media_resolver = media_resolver
    bible_repository = getattr(request.app.state, "asset_bible_repository", None)
    if bible_repository is not None:
        service.asset_bible_repository = bible_repository
    scene_repository = getattr(request.app.state, "scene_repository", None)
    if scene_repository is not None:
        service.scene_repository = scene_repository
    return service, revisions



def _bind_asset_manifest(request: Request, plan: dict[str, Any], principal: ExecutionPrincipal, revision: int | None):
    bound = dict(plan)
    # Never trust a client-supplied reserved field, even when pinning is omitted.
    bound.pop("_cinestage_asset_manifest", None)
    if revision is None:
        return bound
    repository = getattr(request.app.state, "celstudio_asset_manifest_repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="CelStudio asset manifest repository is not configured")
    if "assets:read" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required asset scope: assets:read")
    from cinestage.celstudio.manifest_repository import CelStudioAssetManifestNotFoundError
    try:
        stored = repository.get(tenant_id=principal.tenant_id, project_id=principal.project_id,
            celstudio_project_id=principal.project_id, revision=revision)
    except CelStudioAssetManifestNotFoundError as exc:
        raise HTTPException(status_code=404, detail="CelStudio asset manifest revision not found") from exc
    manifest = stored.manifest
    # Every generation route in this compiled plan (keyframe and/or video) must
    # consume the exact Asset Bible revision captured by the native manifest.
    # This keeps hybrid routes aligned while leaving either route usable alone.
    expected_snapshot_id = f"{manifest.bible_id}:r{manifest.bible_revision}"
    routes = bound.get("routes") or []
    for route_plan in routes:
        package = route_plan.get("prompt_package") if isinstance(route_plan, dict) else None
        if not package:
            continue
        if package.get("asset_snapshot_id") != expected_snapshot_id:
            raise HTTPException(
                status_code=422,
                detail="generation prompt package AssetSnapshot does not match the pinned manifest revision",
            )
        if str(package.get("asset_snapshot_version")) != str(manifest.bible_revision):
            raise HTTPException(
                status_code=422,
                detail="generation prompt package AssetSnapshot version does not match the pinned manifest revision",
            )
        pins_by_asset = {pin.asset_id: pin for pin in manifest.pins}
        for binding in package.get("asset_bindings") or []:
            if not isinstance(binding, dict):
                raise HTTPException(status_code=422, detail="generation asset binding is invalid")
            asset_type = binding.get("asset_type")
            if asset_type not in {"character", "environment", "prop"}:
                continue
            pin = pins_by_asset.get(binding.get("asset_id"))
            if pin is None or pin.asset_version_id != binding.get("version_id") or pin.asset_kind != asset_type:
                raise HTTPException(
                    status_code=422,
                    detail="generation asset binding is not covered by the pinned CelStudio manifest",
                )
    bound["_cinestage_asset_manifest"] = {
        "repository_revision": stored.repository_revision,
        "manifest": manifest.to_dict(),
    }
    return bound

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
        execution_plan = _bind_asset_manifest(request, payload.execution_plan, principal, payload.asset_manifest_revision)
        return service.issue_authorization(execution_plan,
            revision_store=revisions, revision_id=payload.revision_id,
            route=payload.route, ttl_seconds=payload.ttl_seconds, principal=principal)
    except (AuthorizationError, ExecutionRejectedError, JobConflictError, JobNotFoundError) as exc:
        raise _translate(exc) from exc


@router.post("/jobs", status_code=202)
def create_job(payload: CreateJobRequest, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    service, revisions = _dependencies(request)
    try:
        execution_plan = _bind_asset_manifest(request, payload.execution_plan, principal, payload.asset_manifest_revision)
        job, created = service.create_authorized_job(execution_plan,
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
