"""Authenticated project-scoped Asset Bible and reference media routes."""
from __future__ import annotations

from enum import Enum
import hashlib
import hmac
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .bible import ReferenceRole
from .repository import AssetBibleConflictError, AssetBibleNotFoundError
from .service import AssetMediaService
from cinestage.director.compiler_models import AssetSnapshot
from cinestage.execution.principal import ExecutionPrincipal, require_execution_principal
from cinestage.execution.video_keyframes import FFmpegKeyframeExtractor
import re

router = APIRouter(prefix="/api/v1/assets", tags=["assets"])
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class ReferenceReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool


class GeneratedKeyframeImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    timestamp_seconds: float = Field(ge=0)
    role: ReferenceRole
    view: str | None = Field(default=None, max_length=128)


class CreateAssetVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)
    description: str | None = Field(default=None, max_length=4000)


class AssetVersionStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    approved: bool | None = None
    locked: bool | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        if self.approved is None and self.locked is None:
            raise ValueError("at least one of approved or locked must be supplied")
        return self


def _services(request: Request):
    repository = getattr(request.app.state, "asset_bible_repository", None)
    media = getattr(request.app.state, "asset_media_service", None)
    if repository is None or media is None:
        raise HTTPException(status_code=503, detail="asset services are not configured")
    return repository, media


@router.get("/provider-media/{token}")
def get_provider_media(token: str, request: Request):
    """Public bearer URL for a provider; signature, expiry, approval and hash are rechecked."""
    resolver = getattr(request.app.state, "provider_media_resolver", None)
    if resolver is None:
        raise HTTPException(status_code=503, detail="provider media gateway is not configured")
    try:
        data, mime_type = resolver.read_token(token)
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(status_code=404, detail="provider media is unavailable") from exc
    return Response(
        content=data, media_type=mime_type,
        headers={
            "Cache-Control": "private, no-store, max-age=0",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )


def _scope(principal: ExecutionPrincipal, required: str) -> None:
    if required not in principal.scopes:
        raise HTTPException(status_code=403, detail=f"missing required asset scope: {required}")


def _bible(repository, principal: ExecutionPrincipal, bible_id: str):
    try:
        return repository.get(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            bible_id=bible_id,
        )
    except AssetBibleNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Asset Bible not found") from exc


@router.get("/bibles/{bible_id}")
def get_asset_bible(
    bible_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    _scope(principal, "assets:read")
    repository, _ = _services(request)
    return _bible(repository, principal, bible_id).model_dump(mode="json")




@router.get("/bibles/{bible_id}/snapshot")
def get_generation_asset_snapshot(
    bible_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Return the canonical immutable generation projection of an approved Asset Bible."""
    _scope(principal, "assets:read")
    repository, _ = _services(request)
    bible = _bible(repository, principal, bible_id)
    try:
        snapshot = AssetSnapshot.from_asset_bible(bible)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=f"Asset Bible is not generation-ready: {exc}") from exc
    canonical = json.dumps(
        snapshot.model_dump(mode="json", exclude_none=True),
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return {
        "snapshot": snapshot.model_dump(mode="json", exclude_none=True),
        "snapshot_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "bible_revision": bible.revision,
    }


@router.post("/bibles/{bible_id}/assets/{asset_id}/versions", status_code=201)
def create_asset_version(
    bible_id: str, asset_id: str, payload: CreateAssetVersionRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    _scope(principal, "assets:write")
    repository, media_service = _services(request)
    bible = _bible(repository, principal, bible_id)
    if bible.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail=f"Asset Bible revision conflict: expected {payload.expected_revision}, found {bible.revision}")
    try:
        updated, version = media_service.create_version(
            bible, asset_id=asset_id, description=payload.description,
        )
        repository.save(
            updated, tenant_id=principal.tenant_id, project_id=principal.project_id,
            expected_revision=bible.revision,
        )
        return {"bible_revision": updated.revision, "asset_id": asset_id, "version": version.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AssetBibleConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/status")
def update_asset_version_status(
    bible_id: str, asset_id: str, version_id: str, payload: AssetVersionStatusRequest,
    request: Request, principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    _scope(principal, "assets:review")
    repository, media_service = _services(request)
    bible = _bible(repository, principal, bible_id)
    if bible.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail=f"Asset Bible revision conflict: expected {payload.expected_revision}, found {bible.revision}")
    try:
        updated = media_service.update_version_status(
            bible, asset_id=asset_id, version_id=version_id,
            approved=payload.approved, locked=payload.locked,
        )
        if updated is not bible:
            repository.save(
                updated, tenant_id=principal.tenant_id, project_id=principal.project_id,
                expected_revision=bible.revision,
            )
        version = next(v for a in updated.assets if a.asset_id == asset_id for v in a.versions if v.version_id == version_id)
        return {"bible_revision": updated.revision, "asset_id": asset_id, "version": version.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AssetBibleConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references", status_code=201)
async def upload_reference_image(
    bible_id: str, asset_id: str, version_id: str, request: Request,
    role: ReferenceRole,
    view: str | None = None,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    _scope(principal, "assets:write")
    repository, media_service = _services(request)
    mime_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=415, detail="supported image types are JPEG, PNG, and WebP")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > _MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="image exceeds 20 MiB upload limit")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid Content-Length") from exc
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="image exceeds 20 MiB upload limit")
        chunks.append(chunk)
    data = b"".join(chunks)
    bible = _bible(repository, principal, bible_id)
    idempotency_key = request.headers.get("idempotency-key")
    stage_upload = getattr(repository, "stage_media_upload", None)
    media_upload_attempt = None
    if idempotency_key and callable(stage_upload):
        digest = hashlib.sha256(data).hexdigest()
        fingerprint_payload = {
            "asset_id": asset_id, "version_id": version_id,
            "reference_id": digest, "mime_type": mime_type,
            "role": role.value, "view": view,
        }
        fingerprint = hashlib.sha256(json.dumps(
            fingerprint_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        try:
            stage_upload(
                tenant_id=principal.tenant_id, project_id=principal.project_id,
                bible_id=bible_id, idempotency_key=idempotency_key,
                request_fingerprint=fingerprint, asset_id=asset_id,
                version_id=version_id, reference_id=digest,
                role=role.value, view=view,
            )
            attempt_reader = getattr(repository, "media_upload_attempt", None)
            attempt_validator = getattr(repository, "validate_media_upload_attempt", None)
            if not callable(attempt_reader) or not callable(attempt_validator):
                raise HTTPException(
                    status_code=503,
                    detail="durable upload fencing is not configured for this repository",
                )
            attempt = attempt_reader(
                tenant_id=principal.tenant_id, project_id=principal.project_id,
                bible_id=bible_id, idempotency_key=idempotency_key,
            )
            if attempt is None or attempt["reference_id"] != digest:
                raise AssetBibleConflictError("durable media upload attempt is missing or mismatched")
            if attempt["state"] == "staged":
                media_upload_attempt = {**attempt, "idempotency_key": idempotency_key}
            publication_check = None
            if attempt["state"] == "staged":
                attempt_id = attempt["attempt_id"]
                fencing_generation = attempt["fencing_generation"]
                if not isinstance(attempt_id, str) or not isinstance(fencing_generation, int):
                    raise AssetBibleConflictError("durable media upload attempt has no valid fencing identity")
                def publication_check(locked_digest: str) -> None:
                    if locked_digest != digest:
                        raise AssetBibleConflictError("media digest changed during upload publication")
                    attempt_validator(
                        tenant_id=principal.tenant_id, project_id=principal.project_id,
                        bible_id=bible_id, idempotency_key=idempotency_key,
                        attempt_id=attempt_id, fencing_generation=fencing_generation,
                        reference_id=digest,
                    )
            elif attempt["state"] != "committed":
                raise AssetBibleConflictError("durable media upload attempt is not publishable")
        except AssetBibleConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        result = media_service.add_reference_image(
            bible, asset_id=asset_id, version_id=version_id, data=data,
            mime_type=mime_type, role=role, view=view,
            publication_check=publication_check if idempotency_key and callable(stage_upload) else None,
        )
        if result.bible is not bible:
            save_kwargs = {
                "tenant_id": principal.tenant_id,
                "project_id": principal.project_id,
                "expected_revision": bible.revision,
            }
            if media_upload_attempt is not None:
                save_kwargs["media_upload_attempt"] = media_upload_attempt
            repository.save(result.bible, **save_kwargs)
        return {
            "bible_revision": result.bible.revision,
            "reference": result.reference.model_dump(mode="json"),
            "media": {
                "reference_id": result.media.reference_id,
                "content_sha256": result.media.content_sha256,
                "mime_type": result.media.mime_type,
                "size_bytes": result.media.size_bytes,
            },
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AssetBibleConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references/from-job/{job_id}", status_code=201)
def import_generated_video_keyframe(
    bible_id: str, asset_id: str, version_id: str, job_id: str,
    payload: GeneratedKeyframeImportRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Extract a frame from a tenant-owned completed video into an unapproved Asset Bible reference."""
    _scope(principal, "assets:write")
    _scope(principal, "execution:read")
    repository, media_service = _services(request)
    execution = getattr(request.app.state, "execution_service", None)
    video_store = getattr(request.app.state, "generated_video_store", None)
    extractor = getattr(request.app.state, "video_keyframe_extractor", None)
    if execution is None or video_store is None:
        raise HTTPException(status_code=503, detail="generated video services are not configured")
    if extractor is None:
        extractor = FFmpegKeyframeExtractor()
    try:
        job = execution.get_job(job_id, principal=principal)
    except Exception as exc:
        from cinestage.execution.service import AuthorizationError
        from cinestage.execution.store import JobNotFoundError
        if isinstance(exc, AuthorizationError):
            raise HTTPException(status_code=403, detail="execution job is not accessible") from exc
        if isinstance(exc, JobNotFoundError):
            raise HTTPException(status_code=404, detail="execution job not found") from exc
        raise
    status = getattr(job.status, "value", job.status)
    output = job.output or {}
    provenance = output.get("provenance") if isinstance(output, dict) else None
    asset_uri = output.get("asset_uri") if isinstance(output, dict) else None
    digest = output.get("content_sha256") if isinstance(output, dict) else None
    match = re.fullmatch(r"asset://video/([0-9a-f]{64})", asset_uri or "")
    if status != "succeeded" or not isinstance(provenance, dict) or provenance.get("review_status") != "pending_review":
        raise HTTPException(status_code=409, detail="job output is not available for keyframe review")
    if match is None or digest != match.group(1):
        raise HTTPException(status_code=409, detail="generated video content identity is invalid")
    duration = output.get("duration_seconds")
    if duration is not None and payload.timestamp_seconds > float(duration):
        raise HTTPException(status_code=422, detail="keyframe timestamp exceeds generated video duration")
    try:
        # Reject oversized objects before read_video() allocates the complete MP4.
        # Production stores should implement video_size(); adapters without it
        # retain the extractor's post-read byte limit as a compatibility fallback.
        size_reader = getattr(video_store, "video_size", None)
        max_input_bytes = getattr(extractor, "max_input_bytes", None)
        if callable(size_reader) and isinstance(max_input_bytes, int):
            stored_size = size_reader(digest)
            if not isinstance(stored_size, int) or stored_size < 1:
                raise ValueError("generated video store returned an invalid object size")
            if stored_size > max_input_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="generated video exceeds the configured keyframe extraction input limit",
                )
        video = video_store.read_video(digest)
        if not isinstance(video, bytes) or not video:
            raise ValueError("generated video store returned an empty or invalid payload")
        actual_digest = hashlib.sha256(video).hexdigest()
        if not hmac.compare_digest(actual_digest, digest):
            raise HTTPException(status_code=409, detail="generated video bytes do not match the job output SHA-256")
        frame = extractor.extract_jpeg(video, timestamp_seconds=payload.timestamp_seconds)
    except HTTPException:
        raise
    except (FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=f"keyframe extraction failed: {exc}") from exc
    bible = _bible(repository, principal, bible_id)
    if bible.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail=f"Asset Bible revision conflict: expected {payload.expected_revision}, found {bible.revision}")
    try:
        result = media_service.add_reference_image(
            bible, asset_id=asset_id, version_id=version_id, data=frame,
            mime_type="image/jpeg", role=payload.role, view=payload.view,
            notes=(f"Extracted from generated video job {job.job_id} at "
                   f"{payload.timestamp_seconds:.3f}s; source SHA-256 {digest}. Human review required."),
        )
        if result.bible is not bible:
            repository.save(result.bible, tenant_id=principal.tenant_id,
                project_id=principal.project_id, expected_revision=bible.revision)
        return {
            "bible_revision": result.bible.revision,
            "reference": result.reference.model_dump(mode="json"),
            "source": {"job_id": job.job_id, "video_sha256": digest,
                       "timestamp_seconds": payload.timestamp_seconds},
            "review_required": True,
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AssetBibleConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references/{reference_id}/review")
def review_reference_image(
    bible_id: str, asset_id: str, version_id: str, reference_id: str,
    payload: ReferenceReviewRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    _scope(principal, "assets:review")
    repository, media_service = _services(request)
    bible = _bible(repository, principal, bible_id)
    try:
        updated = media_service.review_reference(
            bible, asset_id=asset_id, version_id=version_id,
            reference_id=reference_id, approved=payload.approved,
        )
        if updated is not bible:
            repository.save(
                updated, tenant_id=principal.tenant_id,
                project_id=principal.project_id, expected_revision=bible.revision,
            )
        return {
            "bible_revision": updated.revision,
            "reference_id": reference_id,
            "approved": payload.approved,
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AssetBibleConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/bibles/{bible_id}/media/{reference_id}")
def read_reference_media(
    bible_id: str, reference_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    _scope(principal, "assets:read")
    repository, media_service = _services(request)
    bible = _bible(repository, principal, bible_id)
    reference = next((
        ref for asset in bible.assets for version in asset.versions
        for ref in version.reference_images if ref.reference_id == reference_id
    ), None)
    if reference is None:
        raise HTTPException(status_code=404, detail="reference media not found")
    if not reference.approved and "assets:review" not in principal.scopes:
        raise HTTPException(status_code=404, detail="reference media not found")
    try:
        data = media_service.store.read(reference_id)
    except (FileNotFoundError, ValueError, OSError) as exc:
        raise HTTPException(status_code=404, detail="reference media is unavailable") from exc
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime_type = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime_type = "image/jpeg"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime_type = "image/webp"
    else:
        raise HTTPException(status_code=415, detail="stored reference is not a supported image")
    return Response(content=data, media_type=mime_type, headers={"Cache-Control": "private, no-store"})
