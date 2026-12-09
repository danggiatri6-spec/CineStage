"""Trusted project workspace resolution.

HTTP handlers deal in logical Series IDs. Storage implementations own the mapping
from those IDs to filesystem workspaces; request payloads never provide paths.
A cloud deployment can implement this protocol with tenant-scoped mounted or
materialized workspaces without changing the CelStudio HTTP handlers.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping, Protocol, runtime_checkable


class SeriesWorkspaceNotFound(LookupError):
    """The authenticated project has no registered CelStudio Series workspace."""


@runtime_checkable
class SeriesWorkspaceProvider(Protocol):
    def resolve_series(self, series_id: str) -> Path:
        """Resolve a logical Series ID to its trusted POSIX workspace."""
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
        # Re-check at use time: removable/mounted workspaces may disappear after startup.
        path = root.resolve()
        if not path.is_dir() or not (path / "series.json").is_file():
            raise SeriesWorkspaceNotFound("CelStudio Series workspace is unavailable")
        return path
