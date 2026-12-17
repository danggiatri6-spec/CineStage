"""Secure, durable persistence for completed LTX video outputs.

The downloader accepts only explicitly allow-listed HTTPS hosts, refuses redirects,
bounds the response size, validates MP4 bytes, and stores content by SHA-256. A
provider/job index makes repeated poll attempts idempotent across worker restarts.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Any, Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener


@dataclass(frozen=True)
class StoredVideo:
    asset_uri: str
    content_sha256: str
    size_bytes: int
    content_type: str
    provider_id: str
    provider_job_id: str


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LocalGeneratedVideoStore:
    """Content-addressed local video store plus an idempotent provider-job index."""

    def __init__(self, root: str | Path, *, max_bytes: int = 512 * 1024 * 1024):
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.root = Path(root).expanduser().resolve()
        self.max_bytes = max_bytes
        self._lock = RLock()

    def _video_path(self, digest: str) -> Path:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid video SHA-256")
        path = self.root / "videos" / digest[:2] / digest[2:4] / f"{digest}.mp4"
        if self.root not in path.resolve().parents:
            raise ValueError("video path escapes storage root")
        return path

    def _index_path(self, provider_id: str, provider_job_id: str) -> Path:
        key = hashlib.sha256(f"{provider_id}\0{provider_job_id}".encode()).hexdigest()
        path = self.root / "jobs" / key[:2] / f"{key}.json"
        if self.root not in path.resolve().parents:
            raise ValueError("video index path escapes storage root")
        return path

    def put_video(self, data: bytes, *, provider_id: str, provider_job_id: str,
                  content_type: str = "video/mp4") -> StoredVideo:
        if not isinstance(data, bytes) or not data or len(data) > self.max_bytes:
            raise ValueError("video bytes are empty or exceed configured maximum")
        if content_type not in {"video/mp4", "application/octet-stream"}:
            raise ValueError("unsupported generated video content type")
        if len(data) < 12 or data[4:8] != b"ftyp":
            raise ValueError("generated video is not a valid ISO-BMFF/MP4 payload")
        if not provider_id or not provider_job_id:
            raise ValueError("provider and provider job identity are required")
        digest = hashlib.sha256(data).hexdigest()
        video_path = self._video_path(digest)
        index_path = self._index_path(provider_id, provider_job_id)
        record = {
            "asset_uri": f"asset://video/{digest}",
            "content_sha256": digest,
            "size_bytes": len(data),
            "content_type": "video/mp4",
            "provider_id": provider_id,
            "provider_job_id": provider_job_id,
        }
        with self._lock:
            if index_path.exists():
                existing = json.loads(index_path.read_text(encoding="utf-8"))
                if existing.get("content_sha256") != digest:
                    raise RuntimeError("provider job already maps to a different persisted video")
                return StoredVideo(**existing)
            video_path.parent.mkdir(parents=True, exist_ok=True)
            if not video_path.exists():
                fd, temp_name = tempfile.mkstemp(prefix=".video-", dir=video_path.parent)
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(data)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temp_name, video_path)
                finally:
                    if os.path.exists(temp_name):
                        os.unlink(temp_name)
            index_path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix=".job-", dir=index_path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(record, handle, sort_keys=True)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, index_path)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
        return StoredVideo(**record)

    def read_video(self, content_sha256: str) -> bytes:
        path = self._video_path(content_sha256)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != content_sha256:
            raise IOError("stored video content hash mismatch")
        return data

    def video_size(self, content_sha256: str) -> int:
        """Return the immutable object's size without loading its bytes."""
        return self._video_path(content_sha256).stat().st_size

    def read_video_range(self, content_sha256: str, start: int, end: int) -> bytes:
        """Read an inclusive byte range without loading the complete MP4."""
        if start < 0 or end < start:
            raise ValueError("invalid video byte range")
        path = self._video_path(content_sha256)
        with path.open("rb") as handle:
            handle.seek(start)
            data = handle.read(end - start + 1)
        if len(data) != end - start + 1:
            raise IOError("stored video range is truncated")
        return data


class LtxOutputPersister:
    """Download LTX result URLs and register durable assets in the local video store."""

    def __init__(self, *, store: LocalGeneratedVideoStore, allowed_hosts: Iterable[str],
                 max_bytes: int = 512 * 1024 * 1024, timeout: float = 60,
                 opener: Any | None = None):
        hosts = frozenset(h.lower().rstrip(".") for h in allowed_hosts if isinstance(h, str) and h.strip())
        if not hosts:
            raise ValueError("at least one exact LTX output host must be allow-listed")
        if max_bytes < 1 or timeout <= 0:
            raise ValueError("max_bytes and timeout must be positive")
        self.store, self.allowed_hosts = store, hosts
        self.max_bytes, self.timeout = max_bytes, timeout
        self.opener = opener or build_opener(_NoRedirect())

    def __call__(self, descriptor: dict[str, Any]) -> dict[str, Any]:
        url = descriptor.get("video_url")
        parsed = urlparse(url or "")
        host = (parsed.hostname or "").lower().rstrip(".")
        if (parsed.scheme != "https" or host not in self.allowed_hosts
                or parsed.username or parsed.password or parsed.port not in (None, 443)
                or parsed.fragment):
            raise ValueError("LTX video URL must use HTTPS on an explicitly allow-listed host")
        request = Request(url, headers={"Accept": "video/mp4,application/octet-stream"}, method="GET")
        try:
            response = self.opener.open(request, timeout=self.timeout)
        except HTTPError as exc:
            raise RuntimeError(f"LTX output download rejected HTTP status {exc.code}") from exc
        except URLError as exc:
            raise RuntimeError(f"LTX output download failed: {exc.reason}") from exc
        with response:
            if getattr(response, "status", 200) != 200:
                raise RuntimeError("LTX output download returned a non-200 status")
            final_url = urlparse(response.geturl())
            if final_url.scheme != "https" or (final_url.hostname or "").lower().rstrip(".") not in self.allowed_hosts:
                raise ValueError("LTX output download changed to a non-allow-listed URL")
            content_type = (response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type not in {"video/mp4", "application/octet-stream"}:
                raise ValueError("LTX output response is not MP4 content")
            length = response.headers.get("Content-Length")
            if length is not None:
                try:
                    declared_length = int(length)
                except (TypeError, ValueError) as exc:
                    raise ValueError("invalid LTX output Content-Length") from exc
                if declared_length < 1 or declared_length > self.max_bytes:
                    raise ValueError("LTX output exceeds configured download limit")
            chunks, total = [], 0
            while True:
                chunk = response.read(min(1024 * 1024, self.max_bytes + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > self.max_bytes:
                    raise ValueError("LTX output exceeds configured download limit")
                chunks.append(chunk)
        stored = self.store.put_video(
            b"".join(chunks), provider_id=str(descriptor["provider_id"]),
            provider_job_id=str(descriptor["provider_job_id"]), content_type=content_type,
        )
        # Preserve provider-reported technical metadata as descriptive fields;
        # byte identity and MIME type remain derived from the downloaded payload.
        duration = descriptor.get("duration_seconds")
        resolution = descriptor.get("resolution")
        fps = descriptor.get("fps")
        if duration is not None and (not isinstance(duration, (int, float)) or duration <= 0):
            raise ValueError("LTX output duration_seconds must be positive")
        if resolution is not None and (not isinstance(resolution, str) or len(resolution) > 32):
            raise ValueError("LTX output resolution metadata is invalid")
        if fps is not None and (not isinstance(fps, (int, float)) or fps <= 0):
            raise ValueError("LTX output FPS metadata must be positive")
        return {
            "asset_uri": stored.asset_uri,
            "content_sha256": stored.content_sha256,
            "size_bytes": stored.size_bytes,
            "content_type": stored.content_type,
            "provider_id": stored.provider_id,
            "provider_job_id": stored.provider_job_id,
            "model_id": descriptor.get("model_id"),
            "duration_seconds": duration,
            "resolution": resolution,
            "fps": fps,
        }
