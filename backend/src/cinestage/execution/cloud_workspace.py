"""Cloud workspace materialization contract.

Implementations may use S3-compatible object storage, Azure Blob, GCS, or an
internal object store. This module deliberately contains no vendor SDK and keeps
large media out of API request bodies.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class WorkspaceSnapshot:
    tenant_id: str
    project_id: str
    revision: int
    manifest_sha256: str

    def __post_init__(self) -> None:
        import re
        if not self.tenant_id.strip() or not self.project_id.strip():
            raise ValueError("tenant_id and project_id are required")
        if not isinstance(self.revision, int) or isinstance(self.revision, bool) or self.revision < 0:
            raise ValueError("snapshot revision must be a non-negative integer")
        if re.fullmatch(r"[a-f0-9]{64}", self.manifest_sha256) is None:
            raise ValueError("snapshot manifest_sha256 must be a lowercase SHA-256 digest")


@dataclass(frozen=True, slots=True)
class PublishedWorkspace:
    tenant_id: str
    project_id: str
    revision: int
    manifest_sha256: str
    object_prefix: str

    def __post_init__(self) -> None:
        WorkspaceSnapshot(self.tenant_id, self.project_id, self.revision, self.manifest_sha256)
        if not self.object_prefix.strip():
            raise ValueError("published object_prefix is required")


@runtime_checkable
class CloudWorkspaceStore(Protocol):
    def materialize(self, snapshot: WorkspaceSnapshot, destination: Path) -> Path:
        """Download one immutable project snapshot into an isolated empty workspace."""
        ...

    def publish(self, snapshot: WorkspaceSnapshot, workspace: Path, *,
                fencing_token: int) -> PublishedWorkspace:
        """Upload outputs and atomically publish a new immutable manifest."""
        ...

    def discard_temporary(self, tenant_id: str, project_id: str,
                          workspace: Path) -> None:
        """Remove only this job's temporary workspace; never project source assets."""
        ...


@dataclass(frozen=True, slots=True)
class WorkspaceFile:
    """One immutable file entry in a workspace snapshot manifest."""
    relative_path: str
    size_bytes: int
    sha256: str


def validate_workspace_manifest(entries: tuple[WorkspaceFile, ...] | list[WorkspaceFile]) -> tuple[WorkspaceFile, ...]:
    """Validate and canonicalize file entries before materialization or publish.

    Paths are portable POSIX-relative names. Reject traversal, absolute paths,
    Windows separators, duplicate names, invalid sizes and non-SHA256 digests.
    Storage adapters must still enforce filesystem containment while extracting.
    """
    import re

    if not isinstance(entries, (tuple, list)):
        raise TypeError("workspace manifest entries must be a list or tuple")
    seen: set[str] = set()
    normalized: list[WorkspaceFile] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, WorkspaceFile):
            raise TypeError(f"workspace manifest entry {index} must be WorkspaceFile")
        path = entry.relative_path
        if (not isinstance(path, str) or not path or path.startswith("/") or (len(path) >= 2 and path[0].isalpha() and path[1] == ":")
                or "\\" in path or "\x00" in path
                or any(part in ("", ".", "..") for part in path.split("/"))):
            raise ValueError(f"workspace manifest entry {index} has an unsafe relative path")
        if path in seen:
            raise ValueError(f"duplicate workspace path: {path}")
        seen.add(path)
        if not isinstance(entry.size_bytes, int) or isinstance(entry.size_bytes, bool) or entry.size_bytes < 0:
            raise ValueError(f"workspace manifest entry {index} has an invalid size")
        if not isinstance(entry.sha256, str) or re.fullmatch(r"[a-f0-9]{64}", entry.sha256) is None:
            raise ValueError(f"workspace manifest entry {index} has an invalid SHA-256 digest")
        normalized.append(entry)
    return tuple(sorted(normalized, key=lambda item: item.relative_path))


def workspace_manifest_sha256(entries: tuple[WorkspaceFile, ...] | list[WorkspaceFile]) -> str:
    """Hash the canonical manifest representation, independent of input order."""
    canonical = validate_workspace_manifest(entries)
    payload = [
        {"path": item.relative_path, "size_bytes": item.size_bytes, "sha256": item.sha256}
        for item in canonical
    ]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()



def verify_workspace_contents(
    root: Path,
    entries: tuple[WorkspaceFile, ...] | list[WorkspaceFile],
) -> tuple[WorkspaceFile, ...]:
    """Verify an extracted workspace exactly matches its immutable manifest.

    Symlinks, non-regular files, path escapes, missing files, extra files, size
    drift and digest drift are rejected. Hashing is streamed with bounded memory.
    """
    canonical = validate_workspace_manifest(entries)
    root_path = Path(root).resolve(strict=True)
    if not root_path.is_dir():
        raise ValueError("workspace root must be a directory")
    expected = {item.relative_path: item for item in canonical}
    observed: set[str] = set()

    for candidate in root_path.rglob("*"):
        if candidate.is_symlink():
            raise ValueError(f"workspace contains a symbolic link: {candidate.relative_to(root_path).as_posix()}")
        if candidate.is_dir():
            continue
        if not candidate.is_file():
            raise ValueError(f"workspace contains a non-regular file: {candidate.relative_to(root_path).as_posix()}")
        resolved = candidate.resolve(strict=True)
        try:
            resolved.relative_to(root_path)
        except ValueError:
            raise ValueError("workspace file escapes the workspace root") from None
        relative = candidate.relative_to(root_path).as_posix()
        if relative not in expected:
            raise ValueError(f"workspace contains an unmanifested file: {relative}")
        item = expected[relative]
        if candidate.stat().st_size != item.size_bytes:
            raise ValueError(f"workspace file size mismatch: {relative}")
        digest = hashlib.sha256()
        with candidate.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != item.sha256:
            raise ValueError(f"workspace file SHA-256 mismatch: {relative}")
        observed.add(relative)

    missing = sorted(set(expected) - observed)
    if missing:
        raise ValueError("workspace is missing manifested files: " + ", ".join(missing))
    return canonical



def verify_workspace_snapshot(
    root: Path,
    snapshot: WorkspaceSnapshot,
    entries: tuple[WorkspaceFile, ...] | list[WorkspaceFile],
) -> tuple[WorkspaceFile, ...]:
    """Verify both the snapshot's canonical manifest identity and its files."""
    if not isinstance(snapshot, WorkspaceSnapshot):
        raise TypeError("snapshot must be a WorkspaceSnapshot")
    actual_manifest_digest = workspace_manifest_sha256(entries)
    if actual_manifest_digest != snapshot.manifest_sha256:
        raise ValueError("workspace manifest digest does not match the requested snapshot")
    return verify_workspace_contents(root, entries)
