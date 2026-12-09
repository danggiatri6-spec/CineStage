"""Integration tests against the exact patched CelStudio source overlay."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from cinestage.celstudio.native import NativeCelStudioAdapter


SOURCE_ROOT = os.environ.get("CINESTAGE_CELSTUDIO_SOURCE_ROOT")
UPSTREAM_ROOT = os.environ.get("CINESTAGE_CELSTUDIO_UPSTREAM_ROOT")
PROJECT_ROOT = os.environ.get("CINESTAGE_CELSTUDIO_PROJECT_ROOT")
pytestmark = pytest.mark.skipif(
    not SOURCE_ROOT or not UPSTREAM_ROOT or not PROJECT_ROOT,
    reason="requires the pinned upstream checkout, patched source overlay and real project fixture",
)


def test_pinned_native_runtime_loads_compiles_and_renders_png() -> None:
    source_root = Path(SOURCE_ROOT).resolve()
    upstream_root = Path(UPSTREAM_ROOT).resolve()
    project_root = Path(PROJECT_ROOT).resolve()
    expected_commit = os.environ.get("CINESTAGE_CELSTUDIO_COMMIT")
    assert expected_commit, "bootstrap must expose the verified upstream commit"
    assert (upstream_root / ".git").is_dir()
    actual_commit = subprocess.check_output(
        ["git", "-C", str(upstream_root), "rev-parse", "HEAD"], text=True
    ).strip()
    assert actual_commit == expected_commit

    marker = json.loads((source_root / ".cinestage-source.json").read_text(encoding="utf-8"))
    assert marker["upstream_commit"] == expected_commit
    assert marker["patches"] == [
        "0001-celstudio-native-pcm-audio-engine.patch",
        "0002-celstudio-native-audio-project-store.patch",
        "0003-celstudio-native-audio-mux.patch",
        "0004-celstudio-render-audio-integration.patch",
    ]
    assert (source_root / "celstudio" / "v2" / "audio_project.py").is_file()
    assert (project_root / "script.json").is_file()

    adapter = NativeCelStudioAdapter.from_installed_runtime()
    module_path = Path(adapter._project.__file__).resolve()
    assert module_path.is_relative_to(source_root), (
        f"Imported CelStudio from {module_path}, expected patched source checkout {source_root}"
    )

    loaded = adapter.load(project_root)
    assert loaded.script.get("id")
    assert isinstance(loaded.revision, int)

    diagnostics = adapter.validate(project_root)
    assert diagnostics == []

    compiled = adapter.compile(project_root)
    assert isinstance(compiled.film, dict)
    shots = compiled.film.get("shots")
    assert isinstance(shots, list) and shots

    shot = shots[0]
    duration = shot.get("duration")
    assert isinstance(duration, (int, float)) and duration > 0
    png = adapter.render_frame(project_root, shot["id"], min(0.5, float(duration)), width=320)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
