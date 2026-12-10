"""Opt-in smoke test against the real, pinned CelStudio checkout."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import wave

import pytest


PINNED_COMMIT = "ebda4deae5753768e5b42136981799b6fcdbf466"


@pytest.fixture
def real_celstudio_project(tmp_path):
    checkout_value = os.environ.get("CINESTAGE_CELSTUDIO_ROOT")
    if not checkout_value:
        pytest.skip("Set CINESTAGE_CELSTUDIO_ROOT to the pinned CartoonAI checkout")
    checkout = Path(checkout_value).expanduser().resolve()
    marker = checkout / ".cinestage-source.json"
    if marker.is_file():
        metadata = json.loads(marker.read_text(encoding="utf-8"))
        actual = metadata.get("upstream_commit")
    else:
        actual = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=checkout, check=True,
            capture_output=True, text=True,
        ).stdout.strip()
    assert actual == PINNED_COMMIT, f"Unexpected CelStudio source revision: {actual}"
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



def test_pinned_upstream_series_episode_round_trip(tmp_path, real_celstudio_project):
    from celstudio.v2 import project
    from cinestage.celstudio.native import NativeCelStudioAdapter

    series_root = project.create_series(tmp_path, "series-fixture", "Series Fixture")
    adapter = NativeCelStudioAdapter(project)
    loaded = adapter.load_series(series_root)
    assert loaded["series"]["kind"] == "series"
    assert loaded["revision"] == 1

    edited_series = dict(loaded["series"])
    edited_series["cinestage_extension"] = {"director": {"notes": ["preserve"]}}
    saved_series = adapter.save_series(
        series_root, edited_series, expected_revision=loaded["revision"]
    )
    assert saved_series["revision"] == 2
    assert project.load_series(series_root)["cinestage_extension"] == edited_series["cinestage_extension"]
    assert (series_root / "series.previous.json").is_file()

    episode = adapter.create_episode(series_root, "episode-01", "Episode One")
    assert episode["script"]["id"] == "episode-01"
    assert episode["revision"] == 1
    # Series defaults are inherited in the effective view, not flattened into script.json.
    assert episode["script"]["fps"] == project.load_series(series_root)["fps"]
    assert "fps" not in episode["stored_script"]
    assert episode["stored_script"]["title"] == "Episode One"

    episodes = adapter.list_episodes(series_root)
    assert [item["id"] for item in episodes] == ["episode-01"]
    edited_episode = dict(episode["script"])
    edited_episode["cinestage_extension"] = {"episode": {"opaque": True}}
    saved_episode = adapter.save_episode(
        series_root, "episode-01", edited_episode, expected_revision=episode["revision"]
    )
    assert saved_episode.revision == 2
    reloaded = adapter.load_episode(series_root, "episode-01")
    assert reloaded["stored_script"]["cinestage_extension"] == {"episode": {"opaque": True}}
    assert (series_root / "episodes" / "episode-01" / "script.previous.json").is_file()

    with pytest.raises(project.ScriptError):
        adapter.save_series(series_root, edited_series, expected_revision=1)
    with pytest.raises(project.ScriptError):
        adapter.save_episode(series_root, "episode-01", edited_episode, expected_revision=1)
    with pytest.raises(ValueError, match="Invalid Episode id"):
        adapter.load_episode(series_root, "../outside")


def test_pinned_upstream_series_library_catalogue_and_usage(tmp_path, real_celstudio_project):
    from celstudio.v2 import project
    from cinestage.celstudio.native import NativeCelStudioAdapter

    root = project.create_series(tmp_path, "library-fixture", "Library Fixture")
    (root / "characters" / "mina.json").write_text('{"name":"Mina"}', encoding="utf-8")
    (root / "sets" / "room.json").write_text('{"layers":[]}', encoding="utf-8")
    (root / "assets" / "lamp.png").write_bytes(b"fixture")
    adapter = NativeCelStudioAdapter(project)
    loaded = adapter.load_series(root)
    series = dict(loaded["series"])
    series["library"] = {
        "characters": {"mina": "characters/mina.json"},
        "sets": {"room": "sets/room.json"},
        "props": {"lamp": {"sheet": "assets/lamp.png"}},
    }
    saved = adapter.save_series(root, series, expected_revision=loaded["revision"])
    assert saved["revision"] == loaded["revision"] + 1

    catalogue = adapter.series_library_catalogue(root)
    assert catalogue["total"] == 3
    assert catalogue["counts"] == {"characters": 1, "sets": 1, "props": 1}
    assert {item["id"] for item in catalogue["items"]} == {"mina", "room", "lamp"}
    assert adapter.validate_series_library(root) == []
    assert adapter.series_library_usage(root) == {"characters": {}, "sets": {}, "props": {}}
    assert adapter.series_asset_usage(root, "character", "mina") == []


def test_pinned_upstream_action_catalogue_is_authoritative(real_celstudio_project):
    from celstudio.v2 import project
    from cinestage.celstudio.native import NativeCelStudioAdapter

    catalogue = NativeCelStudioAdapter(project).action_catalogue()
    assert {"actor", "prop", "shot"}.issubset(catalogue["verbs"])
    assert any(item["name"] == "walk" for item in catalogue["verbs"]["actor"])
    assert any(item["name"] == "cam" for item in catalogue["verbs"]["shot"])
    assert "x" in catalogue["channels"]
    assert "inout" in catalogue["eases"]



def test_pinned_upstream_native_action_edit_round_trip(real_celstudio_project):
    from celstudio.v2 import project
    from cinestage.celstudio.native import NativeCelStudioAdapter

    # Convert the complete upstream fixture so its real scenes, shots, assets and
    # action tracks are retained under a native Series/Episode layout.
    series_root = project.convert_series(real_celstudio_project)
    adapter = NativeCelStudioAdapter(project)
    before = adapter.load_episode(series_root, "ep01")
    shot = next(item for item in before["script"]["shots"] if item["id"] == "s01")
    original_actions = shot.get("actions", [])
    assert original_actions
    assert any(action.get("do") == "cam" for action in original_actions)

    # This camera key uses the exact native shape already present in the pinned
    # taller-v3 fixture; CelStudio check()/compile_script() remain authoritative.
    camera_key = {
        "on": "shot", "do": "cam", "t": 3.0,
        "x": 630, "y": 395, "zoom": 1.08, "ease": "inout",
    }
    timeline = adapter.patch_episode_timeline(
        series_root, "ep01",
        [{"type": "add_action", "shot_id": "s01", "action": camera_key}],
        expected_revision=before["revision"],
    )

    assert timeline["revision"] == before["revision"] + 1
    after = adapter.load_episode(series_root, "ep01")
    saved_shot = next(item for item in after["script"]["shots"] if item["id"] == "s01")
    assert camera_key in saved_shot["actions"]
    assert [item for item in saved_shot["actions"] if item != camera_key] == original_actions
    assert (series_root / "episodes" / "ep01" / "script.previous.json").is_file()

    # Stale writes must still be rejected by CelStudio's native revision guard.
    with pytest.raises(project.ScriptError):
        adapter.patch_episode_timeline(
            series_root, "ep01",
            [{"type": "remove_action", "shot_id": "s01", "index": 0}],
            expected_revision=before["revision"],
        )

def test_pinned_upstream_episode_timeline_compiles_effective_script(tmp_path, real_celstudio_project):
    from celstudio.v2 import project
    from cinestage.celstudio.native import NativeCelStudioAdapter

    root = project.create_series(tmp_path, "timeline-fixture", "Timeline Fixture")
    adapter = NativeCelStudioAdapter(project)
    episode = adapter.create_episode(root, "episode-01", "Timeline Episode")
    timeline = adapter.compile_episode_timeline(root, "episode-01")
    assert timeline["episode_id"] == "episode-01"
    assert timeline["revision"] == episode["revision"]
    assert timeline["fps"] == episode["script"]["fps"]
    assert isinstance(timeline["shots"], list)
    assert timeline["film"]["schema_version"] == 2


def test_pinned_upstream_episode_library_inheritance_and_local_override(real_celstudio_project):
    from celstudio.v2 import project

    series = {
        "library": {
            "characters": {"mina": "series/characters/mina.json", "leo": "series/characters/leo.json"},
            "sets": {"room": "series/sets/room.json"},
            "props": {"phone": {"sheet": "series/props/phone.png"}},
        },
        "references": [{"id": "ref-series", "label": "Series reference"}],
        "fps": 24,
        "width": 1920,
        "height": 1080,
        "style": {"look": "cinematic"},
    }
    stored = {
        "characters": {"mina": "episodes/ep-01/characters/mina-v2.json"},
        "references": [{"id": "ref-series", "label": "Episode duplicate"}, {"id": "ref-local"}],
        "title": "Episode One",
    }

    effective = project.effective(series, stored)
    assert effective["characters"] == {
        "mina": "episodes/ep-01/characters/mina-v2.json",
        "leo": "series/characters/leo.json",
    }
    assert effective["sets"]["room"] == "series/sets/room.json"
    assert effective["props"]["phone"]["sheet"] == "series/props/phone.png"
    assert [ref["id"] for ref in effective["references"]] == ["ref-series", "ref-local"]
    assert effective["fps"] == 24
    assert effective["width"] == 1920
    assert effective["height"] == 1080
    assert effective["style"] == {"look": "cinematic"}

    stripped = project._strip(series, effective, stored)
    assert stripped["characters"] == {"mina": "episodes/ep-01/characters/mina-v2.json"}
    assert "sets" not in stripped
    assert "props" not in stripped
    assert [ref["id"] for ref in stripped["references"]] == ["ref-local"]
    assert "fps" not in stripped and "width" not in stripped and "height" not in stripped
    assert "style" not in stripped



def test_native_episode_audio_project_round_trip_and_revision_guard(tmp_path, real_celstudio_project):
    from celstudio.v2 import project
    from cinestage.celstudio.native import NativeCelStudioAdapter

    series_root = project.create_series(tmp_path, "audio-series", "Audio Series")
    adapter = NativeCelStudioAdapter(project)
    adapter.create_episode(series_root, "episode-01", "Audio Episode")

    empty = adapter.load_episode_audio(series_root, "episode-01")
    assert empty["revision"] == 0
    assert empty["audio_project"]["schema_version"] == 1
    assert empty["audio_project"]["fps_num"] == 24

    episode_root = series_root / "episodes" / "episode-01"
    media_dir = episode_root / "audio"
    media_dir.mkdir()
    media = media_dir / "dialogue.wav"
    with wave.open(str(media), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes((1000).to_bytes(2, "little", signed=True) * 480)

    audio_data = {
        "schema_version": 1,
        "fps_num": 24,
        "fps_den": 1,
        "sample_rate": 48000,
        "channels": 2,
        "tracks": [{
            "gain_db": 0,
            "muted": False,
            "clips": [{"path": "audio/dialogue.wav", "start_frame": 12}],
        }],
    }
    saved = adapter.save_episode_audio(
        series_root, "episode-01", audio_data, expected_revision=0
    )
    assert saved["revision"] == 1
    assert saved["audio_project"]["tracks"][0]["clips"][0]["path"] == "audio/dialogue.wav"

    loaded = adapter.load_episode_audio(series_root, "episode-01")
    assert loaded["revision"] == 1
    assert loaded["audio_project"]["tracks"][0]["clips"][0]["start_frame"] == 12

    with pytest.raises(ValueError, match="revision conflict"):
        adapter.save_episode_audio(
            series_root, "episode-01", audio_data, expected_revision=0
        )

def test_director_compiler_output_validates_and_renders_in_pinned_runtime(real_celstudio_project):
    """Exercise the actual Director -> native Script -> CelStudio renderer path."""
    from celstudio.v2 import project
    from celstudio.v2.stage import Stage
    from cinestage.celstudio.director_bridge import CelStudioDirectorMapping, CelStudioProjection
    from cinestage.celstudio.native import NativeCelStudioAdapter
    from cinestage.celstudio.native_animation_compiler import NativeAnimationCompiler
    from cinestage.director.compiler_models import DirectorPlan

    root = real_celstudio_project
    base = project.load(root)
    # CelStudio v2 requires integer project FPS; keep the fixture canonical even
    # if a loader or upstream fixture revision exposes it as a numeric float.
    base["fps"] = int(base["fps"])
    character_id = next(iter(base.get("characters", {})), None)
    set_id = next(iter(base.get("sets", {})), None)
    assert character_id is not None, "Pinned fixture must contain at least one character"
    assert set_id is not None, "Pinned fixture must contain at least one set"

    plan = DirectorPlan(
        plan_version="1", compiler_version="1",
        intent_id="native-render-smoke", intent_revision_id="revision-1",
        intent_sha256="a" * 64, task_mode="keyframe",
        duration_seconds=1.0, fps=float(base.get("fps", 24)),
        aspect_ratio="16:9", resolution="720p",
        shot_id="cinestage-director-native-smoke",
        scene_summary="Native Director compiler integration smoke test.",
        participants=({"actor_id": "smoke-actor"},),
        blocking=({
            "actor_id": "smoke-actor",
            "root_transform": {
                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                "rotation": {
                    "x": 0.0, "y": 0.7071067811865475,
                    "z": 0.0, "w": 0.7071067811865476,
                },
            },
            "path": [],
        },),
        performances=(), interactions=(), prop_state_events=(),
        scene_anchors=(), camera={}, beats=(), hard_constraints=(),
        soft_constraints=(), asset_references=(), continuity_requirements=(),
    )
    mapping = CelStudioDirectorMapping(
        set_name=set_id,
        character_by_actor={"smoke-actor": character_id},
        projection=CelStudioProjection(
            pixels_per_meter=100.0, origin_x=320.0, ground_y=500.0,
        ),
    )
    adapter = NativeCelStudioAdapter(project)
    result = NativeAnimationCompiler().compile(
        plan, base, mapping, native_adapter=adapter, project_root=root,
    )
    assert result.validated_by_native_runtime is True
    assert result.shot_id == "cinestage-director-native-smoke"

    # Persist only into this test's disposable copy, then use the pinned compiler
    # and renderer rather than a mock or a hand-built Stage fixture.
    generated = result.script
    saved = project.save(root, generated, expect_revision=base.get("revision", 0))
    assert saved["revision"] == base.get("revision", 0) + 1
    film, _film_path = project.compile_project(root)
    shot = next(item for item in film["shots"] if item["id"] == result.shot_id)
    frame = Stage(film, root, width=320).frame(shot, 0.0, frame_index=0)
    encoded = frame.encodeToData()
    assert encoded is not None
    assert bytes(encoded).startswith(b"\\x89PNG\\r\\n\\x1a\\n")

