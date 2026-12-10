from fastapi.testclient import TestClient
from cinestage.director.api import create_app, configure_scene_services
from cinestage.execution.principal import ExecutionPrincipal
from cinestage.scenes.repository import SQLiteSceneRepository


class Authenticator:
    def authenticate(self, request):
        return ExecutionPrincipal(user_id="u1", tenant_id="t1", project_id="p1",
            scopes=frozenset({"scenes:read", "scenes:write", "scenes:review"}))


def test_scene_api_requires_authentication_and_supports_draft_registration(tmp_path):
    app = create_app()
    configure_scene_services(app, repository=SQLiteSceneRepository(tmp_path / "scenes.sqlite3"))
    client = TestClient(app)
    body = {"scene": {"scene_id":"scene-new","canonical_name":"New Cafe"},
            "initial_version":{"scene_version_id":"scene-new-v1","scene_id":"scene-new","version_number":1}}
    assert client.post("/api/v1/scenes", json=body).status_code == 401
    app.state.execution_authenticator = Authenticator()
    created = client.post("/api/v1/scenes", json=body)
    assert created.status_code == 201, created.text
    assert created.json()["package"]["scene"]["reference_status"] == "reference_required"
    assert client.get("/api/v1/scenes/scene-new").status_code == 200
