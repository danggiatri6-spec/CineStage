"""Durable, content-addressed persistence for ComfyUI image outputs."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Any, Protocol


class ComfyUIImageDownloader(Protocol):
    def download_image(self, *, filename: str, subfolder: str = "", image_type: str = "output") -> bytes: ...


class StoredImageStore:
    """Local immutable image store with provider-job idempotency records."""

    def __init__(self, root: str | Path, *, max_bytes: int = 64 * 1024 * 1024):
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.root = Path(root).expanduser().resolve()
        self.max_bytes = max_bytes
        self._lock = RLock()

    @staticmethod
    def _image_type(data: bytes) -> str:
        if data.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
            return "image/png"
        if data.startswith(b"\\xff\\xd8\\xff"):
            return "image/jpeg"
        if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        raise ValueError("ComfyUI output is not a supported PNG, JPEG, or WebP image")

    def put_image(self, data: bytes, *, provider_id: str, provider_job_id: str) -> dict[str, Any]:
        if not isinstance(data, bytes) or not data or len(data) > self.max_bytes:
            raise ValueError("image bytes are empty or exceed configured maximum")
        if not provider_id or not provider_job_id:
            raise ValueError("provider and provider job identity are required")
        mime_type = self._image_type(data)
        digest = hashlib.sha256(data).hexdigest()
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[mime_type]
        image_path = self.root / "images" / digest[:2] / digest[2:4] / f"{digest}.{extension}"
        job_key = hashlib.sha256(f"{provider_id}\\0{provider_job_id}".encode()).hexdigest()
        index_path = self.root / "image-jobs" / job_key[:2] / f"{job_key}.json"
        if self.root not in image_path.resolve().parents or self.root not in index_path.resolve().parents:
            raise ValueError("image storage path escapes configured root")
        record = {
            "asset_uri": f"asset://image/{digest}",
            "content_sha256": digest,
            "size_bytes": len(data),
            "content_type": mime_type,
            "provider_id": provider_id,
            "provider_job_id": provider_job_id,
        }
        with self._lock:
            if index_path.exists():
                existing = json.loads(index_path.read_text(encoding="utf-8"))
                if existing.get("content_sha256") != digest:
                    raise RuntimeError("provider job already maps to a different persisted image")
                return existing
            image_path.parent.mkdir(parents=True, exist_ok=True)
            if not image_path.exists():
                fd, temporary = tempfile.mkstemp(prefix=".image-", dir=image_path.parent)
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(data)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, image_path)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
            index_path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix=".image-job-", dir=index_path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(record, handle, sort_keys=True)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, index_path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        return record

    def read_image(self, content_sha256: str) -> bytes:
        if len(content_sha256) != 64 or any(c not in "0123456789abcdef" for c in content_sha256):
            raise ValueError("invalid image SHA-256")
        for extension in ("png", "jpg", "webp"):
            path = self.root / "images" / content_sha256[:2] / content_sha256[2:4] / f"{content_sha256}.{extension}"
            if path.is_file():
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != content_sha256:
                    raise IOError("stored image content hash mismatch")
                return data
        raise FileNotFoundError(content_sha256)


class ComfyUIImageOutputPersister:
    """Download exactly one completed ComfyUI image and persist it durably."""

    def __init__(self, *, client: ComfyUIImageDownloader, store: StoredImageStore):
        self.client = client
        self.store = store

    def __call__(self, descriptor: dict[str, Any]) -> dict[str, Any]:
        outputs = descriptor.get("outputs")
        if not isinstance(outputs, dict):
            raise ValueError("ComfyUI image output descriptor must contain outputs")
        candidates = []
        for node_id, output in outputs.items():
            if not isinstance(output, dict):
                continue
            images = output.get("images", [])
            if isinstance(images, list):
                for item in images:
                    if isinstance(item, dict):
                        candidates.append((str(node_id), item))
        if len(candidates) != 1:
            raise RuntimeError("first-frame persistence requires exactly one ComfyUI image output")
        _, image = candidates[0]
        filename = image.get("filename")
        subfolder = image.get("subfolder", "")
        image_type = image.get("type", "output")
        if not isinstance(filename, str) or not filename:
            raise ValueError("ComfyUI image output omitted filename")
        if not isinstance(subfolder, str) or not isinstance(image_type, str):
            raise ValueError("ComfyUI image output contains invalid location metadata")
        data = self.client.download_image(filename=filename, subfolder=subfolder, image_type=image_type)
        stored = self.store.put_image(
            data, provider_id=str(descriptor["provider_id"]),
            provider_job_id=str(descriptor["provider_job_id"]),
        )
        return stored
