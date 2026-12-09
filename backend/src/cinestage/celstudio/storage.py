"""Trusted project workspace resolution for desktop and cloud deployments.

HTTP handlers deal in authenticated logical IDs, never client-supplied paths.
Desktop uses an explicit local registry; cloud can use a tenant-scoped mounted
workspace root. Object-store materialization can implement the same principal-aware
contract without changing CelStudio route handlers.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping, Protocol, runtime_checkable

from cinestage.execution.principal import ExecutionPrincipal


class SeriesWorkspaceNotFound(LookupError):
    """The authenticated project has no registered CelStudio Series workspace."""


@runtime_checkable
class SeriesWorkspaceProvider(Protocol):
    def resolve_series(self, series_id: str) -> Path:
        """Resolve a logical Series ID to a trusted local or mounted workspace."""
        ...


@runtime_checkable
class PrincipalSeriesWorkspaceProvider(Protocol):
    def resolve_principal_series(self, principal: ExecutionPrincipal) -> Path:
        """Resolve a workspace using the complete authenticated tenant/project scope."""
        ...


class LocalSeriesWorkspaceProvider:
    """Desktop-MVP provider backed by explicitly registered local directories."""

    def __init__(self, roots: Mapping[str, str | Path]):
        normalized: dict[str, Path] = {}
        for series_id, root in roots.items():
            if (not isinstance(series_id, str) or not series_id
                    or "/" in series_id or "\\" in series_id):
                raise ValueError("Series IDs must be non-empty path-safe strings")
            path = Path(root).expanduser().resolve()
            if not path.is_dir() or not (path / "series.json").is_file():
                raise ValueError(f"Not a CelStudio Series directory: {path}")
            normalized[series_id] = path
        self._roots = normalized

    def resolve_series(self, series_id: str) -> Path:
        if not isinstance(series_id, str) or not series_id:
            raise SeriesWorkspaceNotFound("CelStudio Series not found")
        root = self._roots.get(series_id)
        if root is None:
            raise SeriesWorkspaceNotFound("CelStudio Series not found")
        path = root.resolve()
        if not path.is_dir() or not (path / "series.json").is_file():
            raise SeriesWorkspaceNotFound("CelStudio Series workspace is unavailable")
        return path

    def resolve_principal_series(self, principal: ExecutionPrincipal) -> Path:
        if principal.project_id != principal.project_id.strip():
            raise SeriesWorkspaceNotFound("CelStudio Series not found")
        return self.resolve_series(principal.project_id)


class TenantScopedSeriesWorkspaceProvider:
    """Cloud-ready provider for tenant/project directories on a mounted volume.

    Layout: <root>/<tenant_id>/<project_id>/series.json.
    The API still passes only the trusted authenticated principal. The provider
    rejects traversal, symlink escapes, missing workspaces, and cross-project IDs.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise ValueError("Tenant workspace root must be an existing directory")

    @staticmethod
    def _validate_key(value: str, label: str) -> str:
        if (not isinstance(value, str) or not value.strip()
                or value in {".", ".."} or "/" in value or "\\" in value
                or "\x00" in value):
            raise SeriesWorkspaceNotFound(f"Invalid {label}")
        return value

    def resolve_principal_series(self, principal: ExecutionPrincipal) -> Path:
        tenant_id = self._validate_key(principal.tenant_id, "tenant scope")
        project_id = self._validate_key(principal.project_id, "project scope")
        candidate = self.root / tenant_id / project_id
        try:
            path = candidate.resolve(strict=True)
            path.relative_to(self.root)
        except (OSError, ValueError) as exc:
            raise SeriesWorkspaceNotFound("CelStudio Series workspace not found") from exc
        if not path.is_dir() or not (path / "series.json").is_file():
            raise SeriesWorkspaceNotFound("CelStudio Series workspace not found")
        return path

    def resolve_series(self, series_id: str) -> Path:
        # Deliberately unsupported: cloud resolution must include tenant identity.
        raise SeriesWorkspaceNotFound("Tenant identity is required to resolve cloud workspaces")
