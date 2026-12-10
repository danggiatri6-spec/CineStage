"""Project-scoped retrieval for durable generated video artifacts."""
from __future__ import annotations

import re
from typing import Protocol
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from .principal import ExecutionPrincipal, require_execution_principal
from .service import AuthorizationError
from .store import JobNotFoundError

class GeneratedVideoReader(Protocol):
    """Storage contract implemented by local disks and cloud object stores."""

    def read_video(self, content_sha256: str) -> bytes: ...


router = APIRouter(prefix="/api/v1/execution/jobs", tags=["generated-media"])
_VIDEO_URI = re.compile(r"^asset://video/([0-9a-f]{64})$")


@router.get("/{job_id}/video")
def get_generated_video(
    job_id: str,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Stream a completed video only through its tenant/project-scoped execution job."""
    service = getattr(request.app.state, "execution_service", None)
    store = getattr(request.app.state, "generated_video_store", None)
    if service is None or store is None:
        raise HTTPException(status_code=503, detail="generated video services are not configured")
    try:
        job = service.get_job(job_id, principal=principal)
    except AuthorizationError as exc:
        raise HTTPException(status_code=403, detail="execution job is not accessible") from exc
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail="execution job not found") from exc

    status = getattr(job.status, "value", job.status)
    if status != "succeeded":
        raise HTTPException(status_code=409, detail="generated video is not ready")
    output = job.output or {}
    asset_uri = output.get("asset_uri") if isinstance(output, dict) else None
    match = _VIDEO_URI.fullmatch(asset_uri or "")
    if match is None:
        raise HTTPException(status_code=404, detail="generated video asset is unavailable")
    digest = match.group(1)
    declared_digest = output.get("content_sha256")
    if declared_digest is not None and declared_digest != digest:
        raise HTTPException(status_code=409, detail="generated video asset metadata is inconsistent")
    try:
        data = store.read_video(digest)
    except (FileNotFoundError, ValueError, OSError) as exc:
        raise HTTPException(status_code=404, detail="generated video asset is unavailable") from exc
    return Response(
        content=data,
        media_type="video/mp4",
        headers={
            "Content-Length": str(len(data)),
            "Content-Disposition": 'inline; filename="generated.mp4"',
            "Cache-Control": "private, no-store, max-age=0",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )
