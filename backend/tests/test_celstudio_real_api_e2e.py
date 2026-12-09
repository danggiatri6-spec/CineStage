"""Real HTTP screenplay -> native CelStudio Episode -> MP4 end-to-end gate.

Requires the pinned CelStudio project provisioned by scripts/bootstrap_celstudio.sh.
The test intentionally uses the public API boundary and a real native runtime;
it does not replace the engine with a fake adapter.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinestage.director.api import configure_celstudio_series, create_app
from cinestage.execution.principal import ExecutionPrincipal
from cinestage.celstudio.native import NativeCelStudioAdapter


PROJECT_ROOT = os.environ.get("CINESTAGE_CELSTUDIO_PROJECT_ROOT")
pytestmark = pytest.mark.skipif(
    not PROJECT_ROOT,
    reason="requires the pinned CelStudio project fixture provisioned by bootstrap",
)


class _LocalTestAuthenticator:
    def __init__(self, project_id: str):
        self.project_id = project_id

    def authenticate(self, _request):
        return ExecutionPrincipal(
            user_id="e2e-user",
            tenant_id="e2e-tenant",
            project_id=self.project_id,
            scopes=frozenset({"scripts:read", "scripts:write"}),
        )


def test_real_http_screenplay_to_native_episode_mp4(tmp_path: Path) -> None:
    source = Path(PROJECT_ROOT).expanduser().resolve()
    assert (source / "script.json").is_file()
    assert shutil.which("ffmpeg"), "CI must install FFmpeg"
    ffprobe = shutil.which("ffprobe")
    assert ffprobe, "CI must install ffprobe"

    # Conversion works on an isolated copy; the pinned upstream fixture is immutable.
    copied_project = tmp_path / "taller-v3"
    shutil.copytree(source, copied_project)

    from celstudio.v2 import project as celstudio_project

    series_root = celstudio_project.convert_series(copied_project)
    series_root = Path(series_root).resolve()
    assert (series_root / "series.json").is_file()

    adapter = NativeCelStudioAdapter.from_installed_runtime()
    app = create_app()
    series_id = "e2e-series"
    configure_celstudio_series(app, {series_id: series_root}, adapter=adapter)
    app.state.execution_authenticator = _LocalTestAuthenticator(series_id)
    client = TestClient(app)

    created = client.post(
        f"/api/v1/celstudio/series/{series_id}/episodes",
        json={"episode_id": "e2e-episode", "title": "API E2E Episode"},
    )
    assert created.status_code == 201, created.text
    episode = adapter.load_episode(series_root, "e2e-episode")
    character_ids = sorted(episode["script"].get("characters", {}))
    set_ids = sorted(episode["script"].get("sets", {}))
    assert len(character_ids) >= 2, "fixture needs two real CelStudio characters"
    assert set_ids, "fixture needs at least one real CelStudio set"

    screenplay = {
        "screenplay_id": "real-api-e2e",
        "scenes": [{
            "scene_id": "e2e-scene",
            "set_id": set_ids[0],
            "characters": ["actor-a", "actor-b"],
            "beats": [
                {
                    "type": "dialogue", "speaker": "actor-a",
                    "text": "We need to finish this scene.",
                    "duration_seconds": 3.0,
                },
                {
                    "type": "action", "actor_id": "actor-b",
                    "text": "The listener turns toward the door.",
                    "duration_seconds": 1.0,
                },
            ],
        }],
    }
    planned = client.post(
        "/api/v1/director/plan-screenplay-coverage",
        json={"screenplay": screenplay, "fps": 24},
    )
    assert planned.status_code == 200, planned.text
    coverage = planned.json()
    plans = [item["director_plan"] for item in coverage["shots"]]
    shot_ids = [item["shot_id"] for item in plans]
    assert len(shot_ids) == 4
    assert coverage["timeline"]["total_frames"] == 96

    imported = client.post(
        f"/api/v1/celstudio/series/{series_id}/episodes/e2e-episode/director-sequence-import",
        json={
            "director_plans": plans,
            "approved_shot_ids": shot_ids,
            "set_name": set_ids[0],
            "character_by_actor": {
                "actor-a": character_ids[0],
                "actor-b": character_ids[1],
            },
            "projection": {
                "pixels_per_meter": 100.0,
                "origin_x": 640.0,
                "ground_y": 800.0,
            },
            "expected_revision": episode["revision"],
        },
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["saved"] is True
    assert imported.json()["shot_ids"] == shot_ids
    assert imported.json()["native_validation"] == []

    timeline = client.get(
        f"/api/v1/celstudio/series/{series_id}/episodes/e2e-episode/timeline"
    )
    assert timeline.status_code == 200, timeline.text
    native_shots = timeline.json()["shots"]
    assert [item["id"] for item in native_shots] == shot_ids
    assert len(native_shots) == 4

    frame = client.get(
        f"/api/v1/celstudio/series/{series_id}/episodes/e2e-episode/shots/{shot_ids[0]}/frame",
        params={"t": 0.0, "width": 320},
    )
    assert frame.status_code == 200, frame.text
    assert frame.headers["content-type"].startswith("image/png")
    assert frame.content.startswith(b"\x89PNG\r\n\x1a\n")

    exported = client.post(
        f"/api/v1/celstudio/series/{series_id}/episodes/e2e-episode/export",
        params={"width": 320, "include_audio": "false"},
    )
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("video/mp4")
    output = tmp_path / "api-e2e.mp4"
    output.write_bytes(exported.content)
    assert output.stat().st_size > 1024

    probe = subprocess.run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,nb_frames",
            "-of", "json", str(output),
        ],
        check=True, capture_output=True, text=True,
    )
    metadata = json.loads(probe.stdout)
    video = [stream for stream in metadata.get("streams", []) if stream.get("codec_type") == "video"]
    assert len(video) == 1, metadata
    assert video[0]["codec_name"] == "h264", metadata
    assert video[0]["width"] == 320, metadata
    assert int(video[0]["nb_frames"]) == coverage["timeline"]["total_frames"], metadata
    assert not [stream for stream in metadata.get("streams", []) if stream.get("codec_type") == "audio"], metadata
