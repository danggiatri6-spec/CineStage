"""Versioned persistence for CelStudio asset manifests.

The local JSON adapter is intended for development and single-node deployments.
Repository keys are derived from authenticated scope and hashed before use;
clients never provide storage paths. Historical revisions are immutable.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Protocol

from .asset_manifest import CelStudioAssetManifest


class CelStudioAssetManifestConflictError(RuntimeError):
    """Raised when the caller's expected repository revision is stale."""


class CelStudioAssetManifestNotFoundError(KeyError):
    """Raised when a manifest or historical revision does not exist."""


@dataclass(frozen=True, slots=True)
class StoredCelStudioAssetManifest:
    repository_revision: int
    manifest: CelStudioAssetManifest


class CelStudioAssetManifestRepository(Protocol):
    def get(self, *, tenant_id: str, project_id: str, celstudio_project_id: str,
            revision: int | None = None) -> StoredCelStudioAssetManifest: ...

    def save(self, manifest: CelStudioAssetManifest, *, tenant_id: str, project_id: str,
             celstudio_project_id: str, expected_revision: int) -> StoredCelStudioAssetManifest: ...


class LocalJsonCelStudioAssetManifestRepository:
    """Atomic, append-only local JSON history with optimistic concurrency."""

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self._lock = RLock()

    @staticmethod
    def _key(value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("manifest repository scope values must be non-empty strings")
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _directory(self, tenant_id: str, project_id: str, celstudio_project_id: str) -> Path:
        path = (self.root / self._key(tenant_id) / self._key(project_id)
                / self._key(celstudio_project_id))
        if self.root not in path.resolve().parents:
            raise ValueError("manifest repository path escapes configured root")
        return path

    @staticmethod
    def _read(path: Path) -> StoredCelStudioAssetManifest:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != {"repository_revision", "manifest"}:
            raise IOError("stored CelStudio manifest record has an invalid shape")
        return StoredCelStudioAssetManifest(
            repository_revision=payload["repository_revision"],
            manifest=CelStudioAssetManifest.from_dict(payload["manifest"]),
        )

    def get(self, *, tenant_id: str, project_id: str, celstudio_project_id: str,
            revision: int | None = None) -> StoredCelStudioAssetManifest:
        directory = self._directory(tenant_id, project_id, celstudio_project_id)
        with self._lock:
            if revision is None:
                current = directory / "current.json"
                path = current
            else:
                if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
                    raise ValueError("manifest repository revision must be a positive integer")
                path = directory / "history" / f"{revision:020d}.json"
            try:
                stored = self._read(path)
            except FileNotFoundError as exc:
                raise CelStudioAssetManifestNotFoundError(
                    f"CelStudio asset manifest revision {revision or 'current'} not found"
                ) from exc
        manifest = stored.manifest
        if manifest.project_id != project_id or manifest.project_id != project_id:
            raise IOError("stored manifest project identity does not match repository scope")
        return stored

    def save(self, manifest: CelStudioAssetManifest, *, tenant_id: str, project_id: str,
             celstudio_project_id: str, expected_revision: int) -> StoredCelStudioAssetManifest:
        if manifest.project_id != project_id:
            raise ValueError("manifest project_id does not match authenticated project")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise ValueError("expected manifest repository revision must be a non-negative integer")
        directory = self._directory(tenant_id, project_id, celstudio_project_id)
        with self._lock:
            current_path = directory / "current.json"
            current_revision = 0
            if current_path.exists():
                current = self._read(current_path)
                if current.manifest.project_id != project_id:
                    raise IOError("stored manifest identity mismatch")
                current_revision = current.repository_revision
            if current_revision != expected_revision:
                raise CelStudioAssetManifestConflictError(
                    f"manifest repository revision conflict: expected {expected_revision}, found {current_revision}"
                )
            next_revision = current_revision + 1
            stored = StoredCelStudioAssetManifest(next_revision, manifest)
            history_dir = directory / "history"
            history_dir.mkdir(parents=True, exist_ok=True)
            current_path.parent.mkdir(parents=True, exist_ok=True)
            history_path = history_dir / f"{next_revision:020d}.json"
            if history_path.exists():
                raise CelStudioAssetManifestConflictError("manifest history revision already exists")
            payload = json.dumps({
                "repository_revision": next_revision,
                "manifest": manifest.to_dict(),
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            self._atomic_write(history_path, payload)
            try:
                self._atomic_write(current_path, payload)
            except Exception:
                history_path.unlink(missing_ok=True)
                raise
            return stored

    @staticmethod
    def _atomic_write(path: Path, payload: str) -> None:
        fd, temp_name = tempfile.mkstemp(prefix=".manifest-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
