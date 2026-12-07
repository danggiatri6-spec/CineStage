"""Project-scoped JSON persistence for Asset Bible metadata.

This local adapter is a development/single-node implementation. Keys are hashed
before becoming path components; callers never supply filesystem paths.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Protocol

from .bible import AssetBible


class AssetBibleConflictError(RuntimeError):
    pass


class AssetBibleNotFoundError(KeyError):
    pass


class AssetBibleRepository(Protocol):
    def get(self, *, tenant_id: str, project_id: str, bible_id: str) -> AssetBible: ...
    def save(self, bible: AssetBible, *, tenant_id: str, project_id: str,
             expected_revision: int) -> AssetBible: ...


class LocalJsonAssetBibleRepository:
    """Atomic local JSON repository with optimistic revision checks."""

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self._lock = RLock()

    @staticmethod
    def _key(value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("repository key must be a non-empty string")
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _path(self, tenant_id: str, project_id: str, bible_id: str) -> Path:
        path = self.root / self._key(tenant_id) / self._key(project_id) / (self._key(bible_id) + ".json")
        if self.root not in path.resolve().parents:
            raise ValueError("Asset Bible path escapes repository root")
        return path

    def get(self, *, tenant_id: str, project_id: str, bible_id: str) -> AssetBible:
        path = self._path(tenant_id, project_id, bible_id)
        with self._lock:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise AssetBibleNotFoundError(bible_id) from exc
        bible = AssetBible.model_validate(payload)
        if bible.project_id != project_id or bible.bible_id != bible_id:
            raise IOError("stored Asset Bible identity does not match its repository key")
        return bible

    def save(self, bible: AssetBible, *, tenant_id: str, project_id: str,
             expected_revision: int) -> AssetBible:
        if bible.project_id != project_id:
            raise ValueError("Asset Bible project_id does not match authenticated project")
        path = self._path(tenant_id, project_id, bible.bible_id)
        with self._lock:
            current_revision = 0
            if path.exists():
                current = AssetBible.model_validate_json(path.read_text(encoding="utf-8"))
                if current.project_id != project_id or current.bible_id != bible.bible_id:
                    raise IOError("stored Asset Bible identity mismatch")
                current_revision = current.revision
            if current_revision != expected_revision:
                raise AssetBibleConflictError(
                    f"Asset Bible revision conflict: expected {expected_revision}, found {current_revision}"
                )
            if bible.revision != expected_revision + 1:
                raise ValueError("saved Asset Bible revision must increment exactly once")
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix=".bible-", dir=path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(bible.model_dump_json(indent=2))
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, path)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
        return bible
