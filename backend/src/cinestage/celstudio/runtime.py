"""Stable engine boundary shared by desktop and cloud worker processes.

The native CelStudio adapter is the first implementation. Cloud workers can host
the same contract in isolated worker processes; editor/API code should not import
CelStudio internals or duplicate rendering semantics.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class CelStudioEngineRuntime(Protocol):
    def load_series(self, root: str | Path) -> dict[str, Any]: ...
    def save_series(self, root: str | Path, series: dict[str, Any], *,
                    expected_revision: int) -> dict[str, Any]: ...
    def compile_episode_timeline(self, root: str | Path,
                                 episode_id: str) -> dict[str, Any]: ...
    def patch_episode_timeline(self, root: str | Path, episode_id: str,
                               operations: list[dict[str, Any]], *,
                               expected_revision: int) -> dict[str, Any]: ...
    def render_episode_frame(self, root: str | Path, episode_id: str,
                             shot_id: str, time_seconds: float,
                             width: int | None = None) -> bytes: ...
    def action_catalogue(self) -> dict[str, Any]: ...


def require_engine_runtime(value: Any) -> CelStudioEngineRuntime:
    """Fail during startup/configuration, not halfway through a production task."""
    required = (
        "load_series", "save_series", "compile_episode_timeline",
        "patch_episode_timeline", "render_episode_frame", "action_catalogue",
    )
    missing = [name for name in required if not callable(getattr(value, name, None))]
    if missing:
        raise TypeError("CelStudio engine runtime is missing: " + ", ".join(missing))
    return value
