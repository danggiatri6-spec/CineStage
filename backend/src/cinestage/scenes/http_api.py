"""Authenticated scene registry, reference upload, and human approval routes."""
from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from cinestage.execution.principal import ExecutionPrincipal, require_execution_principal
from cinestage.execution.scene_continuity import (
    SceneEntity, ScenePackage, SceneReferenceAsset, SceneVersion,
    ShotSceneBinding, preflight_scene_binding,
)

from .repository import SceneConflictError, SceneNotFoundError

router = APIRouter(prefix="/api/v1/scenes", tags=["scenes"])
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class CreateSceneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene: SceneEntity
    initial_version: SceneVersion


class ReviewSceneReferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    approved: bool


class CreateSceneVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    change_reason: str = Field(min_length=1, max_length=1000)
    state: dict[str, str] = Field(default_factory=dict)


def _scope(principal: ExecutionPrincipal, scope: str):
    if scope not in principal.scopes:
        raise HTTPException(status_code=403, detail=f"missing required scene scope: {scope}")


def _repository(request: Request):
    repository = getattr(request.app.state, "scene_repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="scene repository is not configured")
    return repository


def _media_store(request: Request):
    store = getattr(request.app.state, "scene_media_store", None)
    if store is None:
        media_service = getattr(request.app.state, "asset_media_service", None)
        store = getattr(media_service, "store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="shared asset media store is not configured")
    return store


def _get(repository, principal, scene_id):
    try:
        return repository.get_record(
            tenant_id=principal.tenant_id, project_id=principal.project_id, scene_id=scene_id
        )
    except SceneNotFoundError as exc:
        raise HTTPException(status_code=404, detail="scene not found") from exc


@router.post("", status_code=201)
def create_scene(payload: CreateSceneRequest, request: Request,
                 principal: ExecutionPrincipal = Depends(require_execution_principal)):
    _scope(principal, "scenes:write")
    repository = _repository(request)
    scene = payload.scene
    version = payload.initial_version
    if scene.reference_status != "reference_required" or scene.active_version_id is not None:
        raise HTTPException(status_code=422, detail="new scenes must start with reference_required and no active version")
    if version.scene_id != scene.scene_id or version.approval != "draft" or version.master_reference_asset_id is not None:
        raise HTTPException(status_code=422, detail="initial scene version must be a draft with no master reference")
    package = ScenePackage(scene=scene, versions=(version,), reference_assets=())
    try:
        revision = repository.create(package, tenant_id=principal.tenant_id, project_id=principal.project_id)
        return {"revision": revision, "package": package.model_dump(mode="json")}
    except SceneConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{scene_id}")
def get_scene(scene_id: str, request: Request,
              principal: ExecutionPrincipal = Depends(require_execution_principal)):
    _scope(principal, "scenes:read")
    repository = _repository(request)
    package, revision = _get(repository, principal, scene_id)
    return {"revision": revision, "package": package.model_dump(mode="json")}


@router.post("/{scene_id}/versions", status_code=201)
def create_scene_version(scene_id: str, payload: CreateSceneVersionRequest, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    _scope(principal, "scenes:write")
    repository = _repository(request)
    package, revision = _get(repository, principal, scene_id)
    if revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail=f"scene revision conflict: expected {payload.expected_revision}, found {revision}")
    active = next((v for v in package.versions if v.scene_version_id == package.scene.active_version_id), None)
    if active is None or active.approval != "approved":
        raise HTTPException(status_code=409, detail="scene needs an approved active version before it can be branched")
    version = SceneVersion(
        scene_version_id=f"scene-ver-{uuid.uuid4().hex}",
        scene_id=scene_id,
        version_number=max(v.version_number for v in package.versions) + 1,
        state_id=f"scene-state-{uuid.uuid4().hex}",
        identity_anchors=active.identity_anchors,
        fixed_elements=active.fixed_elements,
        variable_elements=active.variable_elements,
        change_reason=payload.change_reason,
        state=payload.state,
        approval="draft",
    )
    updated = package.model_copy(update={"versions": (*package.versions, version)})
    try:
        next_revision = repository.save(updated, tenant_id=principal.tenant_id,
            project_id=principal.project_id, expected_revision=revision)
    except SceneConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"revision": next_revision, "version": version.model_dump(mode="json")}


@router.post("/{scene_id}/versions/{version_id}/references", status_code=201)
async def upload_scene_reference(scene_id: str, version_id: str, request: Request,
        role: str, viewpoint: str | None = None,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    _scope(principal, "scenes:write")
    repository = _repository(request)
    media_store = _media_store(request)
    mime_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=415, detail="supported image types are JPEG, PNG, and WebP")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="image exceeds 20 MiB upload limit")
        chunks.append(chunk)
    data = b"".join(chunks)
    package, revision = _get(repository, principal, scene_id)
    version = next((v for v in package.versions if v.scene_version_id == version_id), None)
    if version is None:
        raise HTTPException(status_code=404, detail="scene version not found")
    if version.approval != "draft":
        raise HTTPException(status_code=409, detail="approved or archived scene versions are immutable; create a new version")
    allowed_roles = {"master_establishing", "view_angle", "floor_plan", "layout", "detail",
                     "lighting_state", "weather_state", "temporal_state", "continuity_plate"}
    if role not in allowed_roles:
        raise HTTPException(status_code=422, detail="unsupported scene reference role")
    try:
        stored = media_store.put_image(data, mime_type=mime_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    asset_id = f"scene-ref-{uuid.uuid4().hex}"
    reference = SceneReferenceAsset(
        asset_id=asset_id, scene_id=scene_id, scene_version_id=version_id,
        role=role, uri=f"asset://sha256/{stored.content_sha256}",
        content_sha256=stored.content_sha256, origin="creator_upload",
        approval="pending", viewpoint=viewpoint,
    )
    updated_version = version.model_copy(update={
        "master_reference_asset_id": asset_id if role == "master_establishing" else version.master_reference_asset_id
    })
    updated = package.model_copy(update={
        "versions": tuple(updated_version if v.scene_version_id == version_id else v for v in package.versions),
        "reference_assets": (*package.reference_assets, reference),
    })
    try:
        next_revision = repository.save(updated, tenant_id=principal.tenant_id,
            project_id=principal.project_id, expected_revision=revision)
    except SceneConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"revision": next_revision, "reference": reference.model_dump(mode="json"),
            "media": {"reference_id": stored.reference_id, "content_sha256": stored.content_sha256,
                      "mime_type": stored.mime_type, "size_bytes": stored.size_bytes}}


@router.post("/{scene_id}/versions/{version_id}/references/{asset_id}/review")
def review_scene_reference(scene_id: str, version_id: str, asset_id: str,
        payload: ReviewSceneReferenceRequest, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    _scope(principal, "scenes:review")
    repository = _repository(request)
    package, revision = _get(repository, principal, scene_id)
    if revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail=f"scene revision conflict: expected {payload.expected_revision}, found {revision}")
    version = next((v for v in package.versions if v.scene_version_id == version_id), None)
    reference = next((a for a in package.reference_assets if a.asset_id == asset_id), None)
    if version is None or reference is None or reference.scene_version_id != version_id:
        raise HTTPException(status_code=404, detail="scene reference not found")
    if version.approval != "draft":
        raise HTTPException(status_code=409, detail="approved or archived scene versions are immutable")
    updated_reference = reference.model_copy(update={"approval": "approved" if payload.approved else "rejected"})
    refs = tuple(updated_reference if a.asset_id == asset_id else a for a in package.reference_assets)
    versions = package.versions
    scene = package.scene
    if payload.approved and version.master_reference_asset_id == asset_id:
        approved_version = version.model_copy(update={"approval": "approved"})
        versions = tuple(approved_version if v.scene_version_id == version_id else v for v in versions)
        scene = scene.model_copy(update={"reference_status": "approved", "active_version_id": version_id})
    elif (not payload.approved and version.master_reference_asset_id == asset_id
          and scene.active_version_id == version_id):
        scene = scene.model_copy(update={"reference_status": "needs_review", "active_version_id": None})
    updated = package.model_copy(update={"scene": scene, "versions": versions, "reference_assets": refs})
    try:
        next_revision = repository.save(updated, tenant_id=principal.tenant_id,
            project_id=principal.project_id, expected_revision=revision)
    except SceneConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"revision": next_revision, "package": updated.model_dump(mode="json")}


@router.post("/{scene_id}/preflight")
def scene_preflight(scene_id: str, binding: ShotSceneBinding, request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    _scope(principal, "scenes:read")
    repository = _repository(request)
    package, revision = _get(repository, principal, scene_id)
    if binding.scene_id != scene_id:
        raise HTTPException(status_code=422, detail="shot binding scene_id does not match route scene_id")
    result = preflight_scene_binding(package, binding)
    return {"scene_revision": revision, "result": result.model_dump(mode="json")}
