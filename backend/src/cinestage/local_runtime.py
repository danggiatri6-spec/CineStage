"""Desktop-local runtime discovery for the embedded CelStudio engine.

CelStudio runs in-process for the desktop MVP; this adapter discovers the
installed, pinned runtime and reports only verified capabilities. It does not
spawn a second editor process or infer cloud/AI availability.
"""
from __future__ import annotations

from datetime import datetime, timezone
from importlib import import_module, metadata
import os
import shutil

from cinestage.runtime_contracts import RuntimeCapability, RuntimeDescriptor, RuntimeHealth


class LocalRuntimeAdapter:
    """Probe the in-process CelStudio runtime without leaking local paths."""

    def __init__(self, *, runtime_id: str | None = None, version: str | None = None):
        self._runtime_id = runtime_id or os.environ.get("CINESTAGE_RUNTIME_ID", "desktop-local")
        self._version = version or self._installed_version()
        if not isinstance(self._runtime_id, str) or not self._runtime_id.strip():
            raise ValueError("runtime_id must be non-empty")
        if not isinstance(self._version, str) or not self._version.strip():
            raise ValueError("version must be non-empty")

    @staticmethod
    def _installed_version() -> str:
        try:
            return metadata.version("cinestage-backend")
        except metadata.PackageNotFoundError:
            return "0.1.0"

    @staticmethod
    def _module(name: str):
        try:
            return import_module(name)
        except Exception:
            return None

    def _probe(self) -> tuple[bool, tuple[RuntimeCapability, ...]]:
        project = self._module("celstudio.v2.project")
        project_api = project is not None and all(
            callable(getattr(project, name, None))
            for name in ("load", "load_raw", "check", "compile_project", "save")
        )
        stage = self._module("celstudio.v2.stage") if project_api else None
        render_available = stage is not None and callable(getattr(stage, "Stage", None))
        audio = self._module("celstudio.v2.audio_project") if project_api else None
        audio_available = audio is not None and all(
            callable(getattr(audio, name, None))
            for name in ("load_project", "save_project", "render_project_audio")
        )
        ffmpeg_available = shutil.which("ffmpeg") is not None

        capabilities = (
            RuntimeCapability(
                "native_project_edit", project_api,
                None if project_api else "Pinned CelStudio project APIs are not importable",
            ),
            RuntimeCapability(
                "native_render", render_available,
                None if render_available else "CelStudio Stage renderer or its graphics dependencies are unavailable",
            ),
            RuntimeCapability(
                "native_audio", audio_available,
                None if audio_available else "Patched CelStudio native audio project module is unavailable",
            ),
            RuntimeCapability(
                "native_mp4_export", render_available and ffmpeg_available,
                None if render_available and ffmpeg_available else
                "Native Stage rendering and FFmpeg are both required for MP4 export",
            ),
        )
        return project_api, capabilities

    def describe(self) -> RuntimeDescriptor:
        _, capabilities = self._probe()
        return RuntimeDescriptor(
            runtime_id=self._runtime_id,
            deployment="desktop_local",
            version=self._version,
            capabilities=capabilities,
            project_format_version="celstudio-v2",
        )

    def health(self) -> RuntimeHealth:
        project_api, _ = self._probe()
        return RuntimeHealth(
            healthy=project_api,
            checked_at=datetime.now(timezone.utc).isoformat(),
            message=None if project_api else "CelStudio project runtime is unavailable",
        )
