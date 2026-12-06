from pathlib import Path
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cinestage.celstudio.http_api import router


class FakeAdapter:
    def load(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo"})
    def load_raw(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo", "raw": True})
    def validate(self, root, script=None):
        return []
    def compile(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo"}, film={"shots": []}, film_path=Path(root)/"film.json")
    def render_frame(self, root, shot_id, t, width=None):
        assert shot_id == "s1" and t == 0.5 and width == 640
        return b"PNG-FRAME"
    def save(self, root, script, expected_revision=None):
        return SimpleNamespace(root=Path(root), script={**script, "revision": expected_revision or 1})


def make_client(tmp_path):
    app = FastAPI()
    app.include_router(router)
    app.state.celstudio_adapter = FakeAdapter()
    app.state.celstudio_projects = {"demo": tmp_path}
    return TestClient(app)


def test_project_routes_load_validate_compile_and_save(tmp_path):
    client = make_client(tmp_path)
    assert client.get("/api/v1/celstudio/projects/demo").json()["script"]["id"] == "demo"
    assert client.get("/api/v1/celstudio/projects/demo/raw").json()["script"]["raw"] is True
    assert client.post("/api/v1/celstudio/projects/demo/validate").json() == {"valid": True, "errors": []}
    assert client.post("/api/v1/celstudio/projects/demo/compile").status_code == 200
    saved = client.put("/api/v1/celstudio/projects/demo", json={"script": {"id": "demo"}, "expected_revision": 5})
    assert saved.status_code == 200 and saved.json()["script"]["revision"] == 5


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

