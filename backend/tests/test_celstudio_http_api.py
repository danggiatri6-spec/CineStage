from pathlib import Path
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cinestage.assets.bible import AssetBible, AssetKind, AssetRecord, AssetVersion
from cinestage.execution.principal import ExecutionPrincipal
from cinestage.celstudio.http_api import router, series_router
from cinestage.celstudio.asset_sync import CelStudioAssetMapping
from cinestage.celstudio.asset_manifest import build_celstudio_asset_manifest
from cinestage.celstudio.manifest_repository import LocalJsonCelStudioAssetManifestRepository


class FakeAdapter:
    def load(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo", "revision": 2}, revision=2, stored_script={"id": "demo", "revision": 2})
    def load_raw(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo", "raw": True, "revision": 2}, revision=2, stored_script={"id": "demo", "raw": True, "revision": 2})
    def validate(self, root, script=None):
        return []
    def compile(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo"}, film={"shots": []}, film_path=Path(root)/"film.json")
    def render_frame(self, root, shot_id, t, width=None):
        assert shot_id == "s1" and t == 0.5 and width == 640
        return b"PNG-FRAME"
    def save(self, root, script, expected_revision=None):
        return SimpleNamespace(root=Path(root), script={**script, "revision": (expected_revision or 0) + 1}, revision=(expected_revision or 0) + 1, stored_script={**script, "revision": (expected_revision or 0) + 1})


def make_client(tmp_path):
    app = FastAPI()
    app.include_router(router)
    app.state.celstudio_adapter = FakeAdapter()
    app.state.celstudio_projects = {"demo": tmp_path}
    return TestClient(app)


def test_project_routes_load_validate_compile_and_save(tmp_path):
    client = make_client(tmp_path)
    loaded = client.get("/api/v1/celstudio/projects/demo").json()
    assert loaded["script"]["id"] == "demo"
    assert loaded["revision"] == 2
    assert loaded["stored_script"]["revision"] == 2
    raw = client.get("/api/v1/celstudio/projects/demo/raw").json()
    assert raw["script"]["raw"] is True
    assert raw["revision"] == 2
    assert client.post("/api/v1/celstudio/projects/demo/validate").json() == {"valid": True, "errors": []}
    assert client.post("/api/v1/celstudio/projects/demo/compile").status_code == 200
    saved = client.put("/api/v1/celstudio/projects/demo", json={"script": {"id": "demo"}, "expected_revision": 5})
    assert saved.status_code == 200 and saved.json()["script"]["revision"] == 6
    assert saved.json()["revision"] == 6
    missing_revision = client.put("/api/v1/celstudio/projects/demo", json={"script": {"id": "demo"}})
    assert missing_revision.status_code == 422


def test_native_frame_route_returns_png(tmp_path):
    response = make_client(tmp_path).get(
        "/api/v1/celstudio/projects/demo/shots/s1/frame?t=0.5&width=640")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == b"PNG-FRAME"


def test_project_routes_do_not_accept_arbitrary_paths(tmp_path):
    assert make_client(tmp_path).get("/api/v1/celstudio/projects/../../etc").status_code in (404, 405)


def test_project_routes_require_runtime_configuration():
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get("/api/v1/celstudio/projects/demo").status_code == 503

def test_director_preview_route_returns_unsaved_native_script(tmp_path):
    class PreviewAdapter(FakeAdapter):
        def load(self, root):
            return SimpleNamespace(root=Path(root), script={
                "id": "demo", "fps": 24, "width": 1920, "height": 1080,
                "characters": {"alice_rig": {}, "bob_rig": {}},
                "sets": {"room": {}}, "props": {}, "shots": [],
            })
    app = FastAPI()
    app.include_router(router)
    app.state.celstudio_adapter = PreviewAdapter()
    app.state.celstudio_projects = {"demo": tmp_path}
    payload = {
        "director_plan": {
            "shot_id": "shot-01", "duration_seconds": 2, "fps": 24,
            "participants": [{"actor_id": "alice"}, {"actor_id": "bob"}],
            "blocking": [
                {"actor_id": "alice", "root_transform": {
                    "position": {"x": -1, "y": 0, "z": 0},
                    "rotation": {"x": 0, "y": 0.70710678, "z": 0, "w": 0.70710678}}},
                {"actor_id": "bob", "root_transform": {
                    "position": {"x": 1, "y": 0, "z": 0},
                    "rotation": {"x": 0, "y": -0.70710678, "z": 0, "w": 0.70710678}}},
            ],
            "performances": [
                {"actor_id": "alice", "gaze_target": {"entity": {"entity_id": "bob"}}},
                {"actor_id": "bob", "gaze_target": {"entity": {"entity_id": "alice"}}},
            ],
            "interactions": [],
        },
        "set_name": "room",
        "character_by_actor": {"alice": "alice_rig", "bob": "bob_rig"},
        "projection": {
            "pixels_per_meter": 100, "origin_x": 640, "ground_y": 600,
            "screen_right_axis": "x", "depth_axis": "z",
        },
    }
    response = TestClient(app).post("/api/v1/celstudio/projects/demo/director-preview", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["saved"] is False
    assert body["native_valid"] is True
    assert body["native_validation"] == []
    assert body["script"]["shots"][0]["id"] == "shot-01"
    assert len([a for a in body["script"]["shots"][0]["actions"] if a["do"] == "look_at"]) == 2




def _manifest_client(tmp_path, *, project_id="demo", scopes=frozenset({"assets:read"})):
    (tmp_path / "script.json").write_text("{}", encoding="utf-8")
    (tmp_path / "characters").mkdir(exist_ok=True)
    (tmp_path / "characters" / "mina.json").write_text(
        '{"parts":{"head":{},"body":{}},"rig":{"head":{},"body":{},"arms":{},"legs":{}}}',
        encoding="utf-8",
    )
    bible = AssetBible(
        project_id=project_id, bible_id="bible-1",
        assets=(AssetRecord(
            asset_id="asset-1", entity_id="entity-1", kind=AssetKind.CHARACTER,
            canonical_name="Mina",
            versions=(AssetVersion(version_id="v1", version_number=1, approved=True, locked=True),),
            active_version_id="v1",
        ),),
    )

    class ManifestAdapter(FakeAdapter):
        def load(self, root):
            return SimpleNamespace(root=Path(root), script={
                "characters": {"mina": "characters/mina.json"}, "sets": {}, "props": {},
            })

    class Repository:
        def get(self, *, tenant_id, project_id, bible_id):
            assert tenant_id == "tenant-1" and project_id == bible.project_id
            assert bible_id == "bible-1"
            return bible

    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(
                user_id="user-1", tenant_id="tenant-1", project_id=project_id, scopes=scopes
            )

    app = FastAPI()
    app.include_router(router)
    app.state.celstudio_adapter = ManifestAdapter()
    app.state.celstudio_projects = {project_id: tmp_path}
    app.state.asset_bible_repository = Repository()
    app.state.execution_authenticator = Authenticator()
    return TestClient(app), bible


def _save_manifest_revision(client, tmp_path, bible, script, mappings):
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path / "verified-manifest-store")
    client.app.state.celstudio_asset_manifest_repository = repository
    manifest = build_celstudio_asset_manifest(bible, tmp_path, script, mappings)
    stored = repository.save(
        manifest, tenant_id="tenant-1", project_id=bible.project_id,
        celstudio_project_id=bible.project_id, expected_revision=0,
    )
    return stored.repository_revision


def test_authenticated_asset_manifest_build_and_verify(tmp_path):
    client, _bible = _manifest_client(tmp_path)
    path = "/api/v1/celstudio/projects/demo/asset-manifest"
    built = client.post(path, json={
        "bible_id": "bible-1", "mappings": [{"asset_id": "asset-1", "target_id": "mina"}]
    })
    assert built.status_code == 200, built.text
    body = built.json()
    assert body["valid"] is True
    assert body["manifest"]["pins"][0]["asset_version_id"] == "v1"

    verified = client.post(path + "/verify", json={
        "bible_id": "bible-1", "manifest": body["manifest"]
    })
    assert verified.status_code == 200, verified.text
    assert verified.json() == {"valid": True, "findings": []}


def test_asset_manifest_api_rejects_cross_project_access(tmp_path):
    client, _bible = _manifest_client(tmp_path, project_id="another-project")
    response = client.post("/api/v1/celstudio/projects/demo/asset-manifest", json={
        "bible_id": "bible-1", "mappings": []
    })
    assert response.status_code == 403


def test_asset_manifest_api_requires_asset_read_scope(tmp_path):
    client, _bible = _manifest_client(tmp_path, scopes=frozenset())
    response = client.post("/api/v1/celstudio/projects/demo/asset-manifest", json={
        "bible_id": "bible-1", "mappings": []
    })
    assert response.status_code == 403



def test_verified_director_preview_blocks_native_asset_drift(tmp_path):
    client, bible = _manifest_client(tmp_path)
    script = {
        "characters": {"mina": "characters/mina.json"}, "sets": {}, "props": {},
    }
    manifest_revision = _save_manifest_revision(
        client, tmp_path, bible, script, [CelStudioAssetMapping("asset-1", "mina")]
    )
    (tmp_path / "characters" / "mina.json").write_text(
        '{"parts":{"head":{}},"rig":{"arms":{}}}', encoding="utf-8"
    )
    payload = {
        "bible_id": "bible-1",
        "asset_manifest_revision": manifest_revision,
        "director_plan": {},
        "set_name": "room",
        "character_by_actor": {},
        "projection": {
            "pixels_per_meter": 100, "origin_x": 640, "ground_y": 600,
            "screen_right_axis": "x", "depth_axis": "z",
        },
    }
    response = client.post(
        "/api/v1/celstudio/projects/demo/director-preview-verified", json=payload
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["preview_blocked"] is True
    assert body["saved"] is False
    assert body["findings"][0]["code"] == "celstudio.manifest_native_drift"



def test_verified_director_preview_rejects_unpinned_set_and_character(tmp_path):
    client, bible = _manifest_client(tmp_path)
    script = {"characters": {"mina": "characters/mina.json"}, "sets": {}, "props": {}}
    manifest_revision = _save_manifest_revision(
        client, tmp_path, bible, script, [CelStudioAssetMapping("asset-1", "mina")]
    )
    payload = {
        "bible_id": "bible-1",
        "asset_manifest_revision": manifest_revision,
        "director_plan": {},
        "set_name": "unmapped-room",
        "character_by_actor": {"alice": "unmapped-rig"},
        "projection": {
            "pixels_per_meter": 100, "origin_x": 640, "ground_y": 600,
            "screen_right_axis": "x", "depth_axis": "z",
        },
    }
    response = client.post(
        "/api/v1/celstudio/projects/demo/director-preview-verified", json=payload
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["preview_blocked"] is True
    assert body["saved"] is False
    assert {item["code"] for item in body["findings"]} >= {
        "celstudio.manifest_unpinned_environment",
        "celstudio.manifest_unpinned_character",
    }



def test_asset_manifest_save_and_historical_read_routes(tmp_path):
    client, bible = _manifest_client(
        tmp_path, scopes=frozenset({"assets:read", "assets:write"})
    )
    # Attach a durable repository to the test app through the client fixture's app state.
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path / "manifest-store")
    client.app.state.celstudio_asset_manifest_repository = repository
    script = {
        "characters": {"mina": "characters/mina.json"}, "sets": {}, "props": {},
    }
    manifest = build_celstudio_asset_manifest(
        bible, tmp_path, script, [CelStudioAssetMapping("asset-1", "mina")]
    ).to_dict()
    base = "/api/v1/celstudio/projects/demo/asset-manifest"
    saved = client.post(base + "/save", json={
        "bible_id": "bible-1", "manifest": manifest, "expected_revision": 0,
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved"] is True
    assert saved.json()["repository_revision"] == 1

    current = client.get(base)
    historical = client.get(base + "?revision=1")
    assert current.status_code == historical.status_code == 200
    assert current.json() == historical.json()
    stale = client.post(base + "/save", json={
        "bible_id": "bible-1", "manifest": manifest, "expected_revision": 0,
    })
    assert stale.status_code == 409



def test_verified_director_preview_rejects_client_supplied_manifest(tmp_path):
    client, _bible = _manifest_client(tmp_path)
    response = client.post(
        "/api/v1/celstudio/projects/demo/director-preview-verified",
        json={
            "bible_id": "bible-1",
            "asset_manifest_revision": 1,
            "asset_manifest": {"pins": []},
            "director_plan": {},
            "set_name": "room",
            "character_by_actor": {},
            "projection": {
                "pixels_per_meter": 100, "origin_x": 640, "ground_y": 600,
                "screen_right_axis": "x", "depth_axis": "z",
            },
        },
    )
    assert response.status_code == 422



class FakeSeriesAdapter(FakeAdapter):
    def load_series(self, root):
        return {"series": {"kind": "series", "id": "demo", "revision": 3}, "revision": 3}
    def save_series(self, root, series, *, expected_revision):
        if expected_revision != 3:
            raise type("ScriptError", (Exception,), {})("stale revision")
        return {"series": {**series, "revision": 4}, "revision": 4}
    def list_episodes(self, root):
        return [{"id": "ep-01", "title": "Episode One", "revision": 2}]
    def create_episode(self, root, episode_id, title=""):
        return {"script": {"id": episode_id, "title": title}, "stored_script": {"id": episode_id, "title": title}, "revision": 1}
    def load_episode(self, root, episode_id):
        return {"script": {"id": episode_id, "fps": 24}, "stored_script": {"id": episode_id}, "revision": 2}
    def render_episode_frame(self, root, episode_id, shot_id, time_seconds=0.0, width=None):
        return b"fake-png"
    def compile_episode_timeline(self, root, episode_id):
        return {"episode_id": episode_id, "revision": 3, "fps": 24, "width": 1920,
                "height": 1080, "duration": 6.0,
                "shots": [{"id": "shot-1", "duration": 6.0, "actors": [], "camera": {}}],
                "film": {"schema_version": 2, "shots": [{"id": "shot-1", "duration": 6.0}]}}
    def validate_series_library(self, root):
        return []
    def action_catalogue(self):
        return {"verbs": {"actor": [{"name": "wave", "params": [{"name": "t"}]}],
                         "shot": [{"name": "cam", "params": [{"name": "t"}, {"name": "x"}]}]},
                "channels": {"x": "numeric"}, "expressions": ["neutral"], "eases": ["inout"]}
    def series_library_catalogue(self, root, **kwargs):
        return {"items": [{"kind": "characters", "id": "mina", "episodes": {"ep-01": 2}, "uses": 2}],
                "total": 1, "counts": {"characters": 1, "sets": 0, "props": 0}, "query": kwargs}
    def series_library_usage(self, root):
        return {"characters": {"mina": {"ep-01": {"scenes": ["sc-1"], "shots": ["sh-1"]}}},
                "sets": {}, "props": {}}
    def series_asset_usage(self, root, kind, asset_id):
        return [{"episode": "ep-01", "path": "scenes[0].cast[0]", "message": "used in ep-01"}]
    def save_episode(self, root, episode_id, script, *, expected_revision):
        if expected_revision != 2:
            raise type("ScriptError", (Exception,), {})("stale revision")
        return SimpleNamespace(root=Path(root) / "episodes" / episode_id, script=script,
                               revision=3, stored_script={**script, "revision": 3})
    def episode_audio_media_path(self, root, episode_id, media_relative_path):
        from pathlib import Path
        candidate = Path(media_relative_path)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("media_path must stay inside the Episode workspace")
        resolved = (Path(root) / candidate).resolve()
        resolved.relative_to(Path(root).resolve())
        if not resolved.is_file() or resolved.suffix.lower() != ".wav":
            raise FileNotFoundError("audio media not found")
        return resolved
    def episode_audio_waveform(self, root, episode_id, media_relative_path, buckets=1000):
        return {
            "path": media_relative_path, "sample_rate": 48000, "channels": 2,
            "total_samples": 8, "duration_seconds": 8 / 48000,
            "bucket_count": buckets,
            "peaks": [{"start_sample": 0, "end_sample": 8,
                       "channels": [{"min": -1.0, "max": 1.0},
                                    {"min": -1.0, "max": 1.0}]} for _ in range(buckets)],
        }
    def import_episode_audio_media(self, root, episode_id, source):
        from pathlib import Path
        payload = Path(source).read_bytes()
        return {
            "path": "audio/imports/test.wav",
            "sample_rate": 48000,
            "channels": 2,
            "bytes_received": len(payload),
        }
    def restore_episode_audio_history(self, root, episode_id, direction, *, expected_revision):
        if expected_revision != 3:
            raise type("AudioProjectError", (ValueError,), {})("audio project revision conflict")
        if direction == "undo":
            return {"audio_project": {"schema_version": 1, "tracks": [], "revision": 4},
                    "revision": 4}
        return {"audio_project": {"schema_version": 1, "tracks": [], "revision": 4},
                "revision": 4}
    def edit_episode_audio(self, root, episode_id, operations, *, expected_revision):
        if expected_revision != 2:
            raise type("AudioProjectError", (ValueError,), {})("audio project revision conflict")
        return {"audio_project": {"schema_version": 1, "tracks": [], "revision": 3},
                "revision": 3}
    def load_episode_audio(self, root, episode_id):
        return {
            "audio_project": {
                "schema_version": 1, "fps_num": 24, "fps_den": 1,
                "sample_rate": 48000, "channels": 2, "tracks": [],
            },
            "revision": 2,
        }
    def save_episode_audio(self, root, episode_id, audio_project, *, expected_revision):
        if expected_revision != 2:
            raise type("AudioProjectError", (ValueError,), {})("audio project revision conflict")
        return {"audio_project": {**audio_project, "revision": 3}, "revision": 3}
    def patch_episode_timeline(self, root, episode_id, operations, *, expected_revision):
        if expected_revision != 2:
            raise type("ScriptError", (Exception,), {})("stale revision")
        for operation in operations:
            if operation.get("type") == "reorder_shots":
                ids = operation.get("shot_ids")
                if not isinstance(ids, list) or len(ids) != len(set(ids)) or set(ids) != {"shot-1", "shot-2"}:
                    raise ValueError("shot_ids must contain every existing shot id exactly once")
        return {"episode_id": episode_id, "revision": 3, "shots": [
            {"id": "shot-2", "duration": 4.0}, {"id": "shot-1", "duration": 2.0}
        ], "operations": operations}


def make_series_client(tmp_path, *, project_id="demo", scopes=frozenset({"scripts:read", "scripts:write"})):
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="user-1", tenant_id="tenant-1",
                                      project_id=project_id, scopes=scopes)
    app = FastAPI()
    app.include_router(series_router)
    app.state.celstudio_adapter = FakeSeriesAdapter()
    app.state.celstudio_series = {project_id: tmp_path}
    app.state.execution_authenticator = Authenticator()
    return TestClient(app)


def test_series_episode_routes_round_trip_and_revision_conflicts(tmp_path):
    client = make_series_client(tmp_path)
    base = "/api/v1/celstudio/series/demo"
    loaded = client.get(base)
    assert loaded.status_code == 200
    assert loaded.json()["revision"] == 3

    listing = client.get(base + "/episodes")
    assert listing.status_code == 200
    assert listing.json()["episodes"][0]["id"] == "ep-01"

    created = client.post(base + "/episodes", json={"episode_id": "ep-02", "title": "Episode Two"})
    assert created.status_code == 201
    assert created.json()["stored_script"]["title"] == "Episode Two"

    episode = client.get(base + "/episodes/ep-01")
    assert episode.status_code == 200
    assert episode.json()["script"]["fps"] == 24
    assert episode.json()["stored_script"] == {"id": "ep-01"}

    saved = client.put(base + "/episodes/ep-01", json={
        "script": {"id": "ep-01", "story": "Updated"}, "expected_revision": 2
    })
    assert saved.status_code == 200
    assert saved.json()["revision"] == 3

    stale = client.put(base, json={
        "series": {"kind": "series", "id": "demo"}, "expected_revision": 2
    })
    assert stale.status_code == 409


def test_series_routes_enforce_scope_and_project_boundary(tmp_path):
    no_scope = make_series_client(tmp_path, scopes=frozenset())
    assert no_scope.get("/api/v1/celstudio/series/demo").status_code == 403
    assert no_scope.put("/api/v1/celstudio/series/demo", json={
        "series": {}, "expected_revision": 0
    }).status_code == 403

    cross_project = make_series_client(tmp_path, project_id="other")
    assert cross_project.get("/api/v1/celstudio/series/demo").status_code == 403


def test_series_route_requires_expected_revisions_and_valid_episode_ids(tmp_path):
    client = make_series_client(tmp_path)
    base = "/api/v1/celstudio/series/demo"
    assert client.put(base, json={"series": {}}).status_code == 422
    assert client.put(base + "/episodes/ep-01", json={"script": {}}).status_code == 422
    assert client.post(base + "/episodes", json={"episode_id": "../escape"}).status_code == 422



def test_series_library_catalogue_usage_and_validation_routes(tmp_path):
    client = make_series_client(tmp_path)
    base = "/api/v1/celstudio/series/demo/library"
    catalogue = client.get(base + "?kind=characters&used=true&limit=20")
    assert catalogue.status_code == 200, catalogue.text
    assert catalogue.json()["items"][0]["id"] == "mina"
    assert catalogue.json()["query"]["kind"] == "characters"

    usage = client.get(base + "/usage")
    assert usage.status_code == 200
    assert usage.json()["usage"]["characters"]["mina"]["ep-01"]["shots"] == ["sh-1"]

    validation = client.get(base + "/validate")
    assert validation.status_code == 200
    assert validation.json() == {"valid": True, "errors": []}

    asset_usage = client.get(base + "/character/mina/usage")
    assert asset_usage.status_code == 200
    assert asset_usage.json()["usage"][0]["episode"] == "ep-01"


def test_series_library_routes_require_read_scope(tmp_path):
    client = make_series_client(tmp_path, scopes=frozenset())
    base = "/api/v1/celstudio/series/demo/library"
    assert client.get(base).status_code == 403
    assert client.get(base + "/usage").status_code == 403


def test_series_action_catalogue_endpoint_uses_native_catalogue_and_read_scope(tmp_path):
    client = make_series_client(tmp_path)
    response = client.get("/api/v1/celstudio/series/demo/action-catalogue")
    assert response.status_code == 200
    payload = response.json()
    assert payload["verbs"]["shot"][0]["name"] == "cam"
    assert payload["channels"]["x"] == "numeric"
    denied = make_series_client(tmp_path, scopes=frozenset()).get(
        "/api/v1/celstudio/series/demo/action-catalogue")
    assert denied.status_code == 403


def test_series_episode_native_timeline_endpoint(tmp_path):
    client = make_series_client(tmp_path)
    response = client.get("/api/v1/celstudio/series/demo/episodes/ep-01/timeline")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["episode_id"] == "ep-01"
    assert payload["revision"] == 3
    assert payload["fps"] == 24
    assert payload["shots"][0]["id"] == "shot-1"
    assert payload["film"]["schema_version"] == 2


def test_series_episode_timeline_patch_updates_duration_and_order(tmp_path):
    client = make_series_client(tmp_path)
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/timeline"
    response = client.patch(path, json={
        "expected_revision": 2,
        "operations": [
            {"type": "set_shot_duration", "shot_id": "shot-1", "duration": 2.0},
            {"type": "reorder_shots", "shot_ids": ["shot-2", "shot-1"]},
        ],
    })
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == 3
    assert [shot["id"] for shot in response.json()["shots"]] == ["shot-2", "shot-1"]


def test_series_episode_timeline_patch_requires_write_scope_and_revision(tmp_path):
    client = make_series_client(tmp_path, scopes=frozenset({"scripts:read"}))
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/timeline"
    denied = client.patch(path, json={"expected_revision": 2,
        "operations": [{"type": "set_shot_duration", "shot_id": "shot-1", "duration": 2}]})
    assert denied.status_code == 403

    writer = make_series_client(tmp_path)
    stale = writer.patch(path, json={"expected_revision": 1,
        "operations": [{"type": "set_shot_duration", "shot_id": "shot-1", "duration": 2}]})
    assert stale.status_code == 409


def test_series_episode_timeline_patch_rejects_invalid_request(tmp_path):
    client = make_series_client(tmp_path)
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/timeline"
    invalid = client.patch(path, json={"expected_revision": 2, "operations": [
        {"type": "reorder_shots", "shot_ids": ["shot-1", "shot-1"]}
    ]})
    assert invalid.status_code == 422
    missing_revision = client.patch(path, json={"operations": []})
    assert missing_revision.status_code == 422


def test_series_episode_timeline_requires_read_scope(tmp_path):
    client = make_series_client(tmp_path, scopes=frozenset())
    response = client.get("/api/v1/celstudio/series/demo/episodes/ep-01/timeline")
    assert response.status_code == 403


def test_series_episode_frame_uses_native_stage_renderer(tmp_path):
    client = make_series_client(tmp_path)
    response = client.get(
        "/api/v1/celstudio/series/demo/episodes/ep-01/shots/shot-1/frame?t=1.25&width=640"
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == b"fake-png"


def test_series_episode_frame_requires_read_scope(tmp_path):
    client = make_series_client(tmp_path, scopes=frozenset())
    response = client.get(
        "/api/v1/celstudio/series/demo/episodes/ep-01/shots/shot-1/frame"
    )
    assert response.status_code == 403



def test_series_episode_audio_project_get_put_and_revision_conflict(tmp_path):
    client = make_series_client(tmp_path)
    base = "/api/v1/celstudio/series/demo/episodes/ep-01/audio"

    loaded = client.get(base)
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["revision"] == 2
    assert loaded.json()["audio_project"]["sample_rate"] == 48000

    project = {
        "schema_version": 1,
        "fps_num": 24,
        "fps_den": 1,
        "sample_rate": 48000,
        "channels": 2,
        "tracks": [],
    }
    saved = client.put(base, json={
        "audio_project": project,
        "expected_revision": 2,
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 3
    assert saved.json()["audio_project"]["revision"] == 3

    stale = client.put(base, json={
        "audio_project": project,
        "expected_revision": 1,
    })
    assert stale.status_code == 409


def test_series_episode_audio_routes_enforce_scopes_and_project_boundary(tmp_path):
    base = "/api/v1/celstudio/series/demo/episodes/ep-01/audio"
    no_read = make_series_client(tmp_path, scopes=frozenset())
    assert no_read.get(base).status_code == 403

    no_write = make_series_client(tmp_path, scopes=frozenset({"scripts:read"}))
    denied = no_write.put(base, json={
        "audio_project": {
            "schema_version": 1, "fps_num": 24, "fps_den": 1,
            "sample_rate": 48000, "channels": 2, "tracks": [],
        },
        "expected_revision": 2,
    })
    assert denied.status_code == 403

    cross_project = make_series_client(tmp_path, project_id="another-project")
    assert cross_project.get(base).status_code == 403



def test_series_episode_audio_media_upload_streams_to_native_importer(tmp_path):
    client = make_series_client(tmp_path)
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio/media"
    response = client.post(
        path,
        content=b"fake-audio-upload",
        headers={"content-type": "application/octet-stream", "x-filename": "dialogue.wav"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["media"]["path"] == "audio/imports/test.wav"
    assert response.json()["media"]["bytes_received"] == len(b"fake-audio-upload")


def test_series_episode_audio_media_upload_requires_write_scope_and_nonempty_body(tmp_path):
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio/media"
    reader = make_series_client(tmp_path, scopes=frozenset({"scripts:read"}))
    denied = reader.post(path, content=b"audio")
    assert denied.status_code == 403

    writer = make_series_client(tmp_path)
    empty = writer.post(path, content=b"")
    assert empty.status_code == 400



def test_series_episode_audio_waveform_requires_read_scope_and_bounds(tmp_path):
    client = make_series_client(tmp_path)
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio/waveform"
    response = client.get(path, params={"media_path": "audio/imports/test.wav", "buckets": 20})
    assert response.status_code == 200, response.text
    assert response.json()["bucket_count"] == 20
    assert response.json()["peaks"][0]["channels"][0]["max"] == 1.0

    denied = make_series_client(tmp_path, scopes=frozenset())
    assert denied.get(path, params={"media_path": "audio/imports/test.wav"}).status_code == 403

    invalid = client.get(path, params={"media_path": "audio/imports/test.wav", "buckets": 5000})
    assert invalid.status_code == 422



def test_series_episode_audio_edit_patch_uses_stable_ids_and_revision(tmp_path):
    client = make_series_client(tmp_path)
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio"
    response = client.patch(path, json={
        "expected_revision": 2,
        "operations": [
            {"type": "move_clip", "track_id": "track-1",
             "clip_id": "clip-1", "start_frame": 48}
        ],
    })
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == 3

    stale = client.patch(path, json={
        "expected_revision": 1,
        "operations": [{"type": "remove_track", "track_id": "track-1"}],
    })
    assert stale.status_code == 409


def test_series_episode_audio_edit_patch_requires_write_scope_and_valid_operations(tmp_path):
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio"
    reader = make_series_client(tmp_path, scopes=frozenset({"scripts:read"}))
    denied = reader.patch(path, json={
        "expected_revision": 2,
        "operations": [{"type": "remove_track", "track_id": "track-1"}],
    })
    assert denied.status_code == 403

    writer = make_series_client(tmp_path)
    invalid = writer.patch(path, json={"expected_revision": 2, "operations": []})
    assert invalid.status_code == 422



def test_series_episode_audio_history_undo_redo_uses_write_scope_and_revision(tmp_path):
    base = "/api/v1/celstudio/series/demo/episodes/ep-01/audio/history"
    client = make_series_client(tmp_path)
    undone = client.post(base + "/undo", json={"expected_revision": 3})
    assert undone.status_code == 200, undone.text
    assert undone.json()["revision"] == 4

    stale = client.post(base + "/redo", json={"expected_revision": 2})
    assert stale.status_code == 409

    invalid = client.post(base + "/sideways", json={"expected_revision": 3})
    assert invalid.status_code == 404

    reader = make_series_client(tmp_path, scopes=frozenset({"scripts:read"}))
    denied = reader.post(base + "/undo", json={"expected_revision": 3})
    assert denied.status_code == 403


def test_series_episode_audio_media_stream_supports_byte_ranges_and_private_cache(tmp_path):
    audio = bytes(range(256)) * 4
    (tmp_path / "preview.wav").write_bytes(audio)
    client = make_series_client(tmp_path)
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio/media"

    full = client.get(path, params={"media_path": "preview.wav"})
    assert full.status_code == 200
    assert full.content == audio
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["content-type"] == "audio/wav"
    assert full.headers["cache-control"] == "private, no-store"

    partial = client.get(path, params={"media_path": "preview.wav"},
                         headers={"Range": "bytes=10-19"})
    assert partial.status_code == 206
    assert partial.content == audio[10:20]
    assert partial.headers["content-range"] == f"bytes 10-19/{len(audio)}"

    suffix = client.get(path, params={"media_path": "preview.wav"},
                        headers={"Range": "bytes=-8"})
    assert suffix.status_code == 206
    assert suffix.content == audio[-8:]

    invalid = client.get(path, params={"media_path": "preview.wav"},
                         headers={"Range": "bytes=9999-"})
    assert invalid.status_code == 416
    assert invalid.headers["content-range"] == f"bytes */{len(audio)}"


def test_series_episode_audio_media_stream_rejects_unsafe_paths_and_requires_read_scope(tmp_path):
    (tmp_path / "preview.wav").write_bytes(b"RIFF")
    path = "/api/v1/celstudio/series/demo/episodes/ep-01/audio/media"
    client = make_series_client(tmp_path)
    unsafe = client.get(path, params={"media_path": "../preview.wav"})
    assert unsafe.status_code == 400

    denied = make_series_client(tmp_path, scopes=frozenset())
    assert denied.get(path, params={"media_path": "preview.wav"}).status_code == 403
