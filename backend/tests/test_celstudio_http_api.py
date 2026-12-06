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
    def validate(self, root):
        return []
    def compile(self, root):
        return SimpleNamespace(root=Path(root), script={"id": "demo"}, film={"shots": []}, film_path=Path(root)/"film.json")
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
    compiled = client.post("/api/v1/celstudio/projects/demo/compile")
    assert compiled.status_code == 200
    assert compiled.json()["film"] == {"shots": []}
    saved = client.put("/api/v1/celstudio/projects/demo", json={"script": {"id": "demo"}, "expected_revision": 5})
    assert saved.status_code == 200
    assert saved.json()["script"]["revision"] == 5


def test_project_routes_do_not_accept_arbitrary_paths(tmp_path):
    response = make_client(tmp_path).get("/api/v1/celstudio/projects/../../etc")
    assert response.status_code in (404, 405)


def test_project_routes_require_runtime_configuration():
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/api/v1/celstudio/projects/demo")
    assert response.status_code == 503
