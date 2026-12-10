"""Project-scoped retrieval for durable generated video artifacts."""
from __future__ import annotations

import re
from typing import Protocol
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from .principal import ExecutionPrincipal, require_execution_principal
from .service import AuthorizationError
from .store import JobNotFoundError

class GeneratedVideoReader(Protocol):
    """Storage contract implemented by local disks and cloud object stores."""

    def read_video(self, content_sha256: str) -> bytes: ...

def _parse_range(value: str | None, size: int) -> tuple[int, int] | None:
    if value is None:
        return None
    if not value.startswith("bytes=") or "," in value:
        raise ValueError("only one byte range is supported")
    spec = value[6:].strip()
    if "-" not in spec:
        raise ValueError("malformed byte range")
    first, last = spec.split("-", 1)
    if not first:
        suffix = int(last)
        if suffix <= 0:
            raise ValueError("invalid suffix byte range")
        return max(0, size - suffix), size - 1
    start = int(first)
    end = size - 1 if not last else int(last)
    if start < 0 or start >= size or end < start:
        raise ValueError("unsatisfiable byte range")
    return start, min(end, size - 1)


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
        size_fn = getattr(store, "video_size", None)
        range_fn = getattr(store, "read_video_range", None)
        if callable(size_fn) and callable(range_fn):
            total_size = int(size_fn(digest))
            if total_size < 1:
                raise FileNotFoundError(digest)
            try:
                selected = _parse_range(request.headers.get("range"), total_size)
            except (ValueError, TypeError):
                return Response(status_code=416, headers={"Content-Range": f"bytes */{total_size}"})
            start, end = selected if selected is not None else (0, total_size - 1)
            status_code = 206 if selected is not None else 200
            def chunks():
                cursor = start
                while cursor <= end:
                    chunk_end = min(cursor + 1024 * 1024 - 1, end)
                    chunk = range_fn(digest, cursor, chunk_end)
                    if not isinstance(chunk, bytes) or len(chunk) != chunk_end - cursor + 1:
                        raise IOError("video range reader returned an invalid chunk")
                    yield chunk
                    cursor = chunk_end + 1
            headers = {
                "Content-Length": str(end - start + 1), "Accept-Ranges": "bytes",
                "Content-Disposition": 'inline; filename="generated.mp4"',
                "Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache",
                "X-Content-Type-Options": "nosniff",
            }
            if selected is not None:
                headers["Content-Range"] = f"bytes {start}-{end}/{total_size}"
            return StreamingResponse(chunks(), status_code=status_code, media_type="video/mp4", headers=headers)
        # Compatibility for older adapters; production cloud stores must implement range methods.
        data = store.read_video(digest)
        try:
            selected = _parse_range(request.headers.get("range"), len(data))
        except (ValueError, TypeError):
            return Response(status_code=416, headers={"Content-Range": f"bytes */{len(data)}"})
        start, end = selected if selected is not None else (0, len(data) - 1)
        headers = {
            "Content-Length": str(end - start + 1), "Accept-Ranges": "bytes",
            "Content-Disposition": 'inline; filename="generated.mp4"',
            "Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        }
        if selected is not None:
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
        return Response(content=data[start:end + 1], status_code=206 if selected is not None else 200,
                        media_type="video/mp4", headers=headers)
    except (FileNotFoundError, ValueError, OSError) as exc:
        raise HTTPException(status_code=404, detail="generated video asset is unavailable") from exc
