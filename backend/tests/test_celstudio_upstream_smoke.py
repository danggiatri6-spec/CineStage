"""Opt-in smoke test against the real, pinned CelStudio checkout."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest


PINNED_COMMIT = "ebda4deae5753768e5b42136981799b6fcdbf466"


@pytest.fixture
def real_celstudio_project(tmp_path):
    checkout_value = os.environ.get("CINESTAGE_CELSTUDIO_ROOT")
    if not checkout_value:
        pytest.skip("Set CINESTAGE_CELSTUDIO_ROOT to the pinned CartoonAI checkout")
    checkout = Path(checkout_value).expanduser().resolve()
    actual = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=checkout, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    assert actual == PINNED_COMMIT, f"Unexpected CelStudio checkout: {actual}"
    source = checkout / "projects" / "taller-v3"
    assert (source / "script.json").is_file()
    target = tmp_path / "taller-v3"
    shutil.copytree(source, target)
    return target


def test_pinned_upstream_project_load_validate_compile_and_render(real_celstudio_project):
    from celstudio.v2 import project
    from celstudio.v2.stage import Stage

    root = real_celstudio_project
    script = project.load(root)
    raw = project.load_raw(root)
    assert script["id"] == "taller-v3"
    assert raw["id"] == "taller-v3"
    assert project.check(script, root) == []

    film, film_path = project.compile_project(root)
    assert film["schema_version"] == 2
    assert film["shots"]
    assert film_path == root / "film.json"

    shot = film["shots"][0]
    stage = Stage(film, root, width=320)
    frame = stage.frame(shot, 0.0, frame_index=0)
    encoded = frame.encodeToData()
    assert encoded is not None
    png = bytes(encoded)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")



def test_native_save_preserves_unknown_fields_and_rejects_stale_revision(real_celstudio_project):
    from celstudio.v2 import project

    root = real_celstudio_project
    raw = project.load_raw(root)
    revision = raw.get("revision", 0)
    edited = project.load(root)
    edited["cinestage_extension"] = {
        "director_notes": "must survive native round-trip",
        "opaque_payload": {"future_field": [1, 2, 3]},
    }

    saved = project.save(root, edited, expect_revision=revision)
    assert saved["revision"] == revision + 1
    persisted = project.load_raw(root)
    assert persisted["revision"] == revision + 1
    assert persisted["cinestage_extension"] == edited["cinestage_extension"]
    assert (root / "script.previous.json").is_file()

    with pytest.raises(project.ScriptError):
        project.save(root, edited, expect_revision=revision)
