"""Cloud workspace materialization contract.

Implementations may use S3-compatible object storage, Azure Blob, GCS, or an
internal object store. This module deliberately contains no vendor SDK and keeps
large media out of API request bodies.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class WorkspaceSnapshot:
    tenant_id: str
    project_id: str
    revision: int
    manifest_sha256: str


@dataclass(frozen=True, slots=True)
class PublishedWorkspace:
    tenant_id: str
    project_id: str
    revision: int
    manifest_sha256: str
    object_prefix: str


@runtime_checkable
class CloudWorkspaceStore(Protocol):
    def materialize(self, snapshot: WorkspaceSnapshot, destination: Path) -> Path:
        """Download one immutable project snapshot into an isolated empty workspace."""
        ...

    def publish(self, snapshot: WorkspaceSnapshot, workspace: Path, *,
                fencing_token: str) -> PublishedWorkspace:
        """Upload outputs and atomically publish a new immutable manifest."""
        ...

    def discard_temporary(self, tenant_id: str, project_id: str,
                          workspace: Path) -> None:
        """Remove only this job's temporary workspace; never project source assets."""
        ...
