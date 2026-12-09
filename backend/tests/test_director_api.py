import pytest
import json
from copy import deepcopy
from pathlib import Path
from fastapi.testclient import TestClient
from cinestage.director.api import app

FIXTURE = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
FIXTURE["status"] = "approved"

def payload():
    return {
        "intent": deepcopy(FIXTURE),
        "asset_snapshot": {"snapshot_id": "assets-r1", "version": "1", "assets": [
            {"entity_id": "woman", "asset_id": "char-w", "version_id": "char-woman-v3", "asset_type": "character", "name": "Woman", "reference_images": ["asset://woman/front.png"]},
            {"entity_id": "man", "asset_id": "char-m", "version_id": "char-man-v2", "asset_type": "character", "name": "Man", "reference_images": ["asset://man/front.png"]},
            {"entity_id": "cup-v1", "asset_id": "prop-cup", "version_id": "cup-v1", "asset_type": "prop", "name": "Cup"},
        ]},
        "provider_capabilities": {"provider_id": "test", "model_id": "test-video", "capability_version": "1", "supported_modes": ["keyframe", "video"]},
        "compilation_request": {"mode": "video"},
    }

def test_health_endpoint():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_compile_endpoint_returns_versioned_plan():
    response = TestClient(app).post("/api/v1/director/compile", json=payload())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["routes"][0]["route"] == "video"
    assert data["routes"][0]["prompt_package"]["asset_snapshot_id"] == "assets-r1"
    assert any("Prop cup-v1 transfers" in x for x in data["plan"]["continuity_requirements"])

def test_compile_endpoint_rejects_unapproved_intent():
    data = payload()
    data["intent"]["status"] = "draft"
    assert TestClient(app).post("/api/v1/director/compile", json=data).status_code == 422

def test_compile_endpoint_reports_missing_character_asset_as_blocking():
    data = payload()
    data["asset_snapshot"]["assets"] = [a for a in data["asset_snapshot"]["assets"] if a["entity_id"] != "woman"]
    response = TestClient(app).post("/api/v1/director/compile", json=data)
    assert response.status_code == 200, response.text
    assert response.json()["compilation_blocked"] is True
    assert response.json()["requires_director_review"] is True


def test_create_app_mounts_series_routes_and_configures_trusted_series(tmp_path):
    from cinestage.director.api import create_app, configure_celstudio_series
    from cinestage.execution.principal import ExecutionPrincipal

    root = tmp_path / "series"
    root.mkdir()
    (root / "series.json").write_text('{"kind":"series","id":"demo"}', encoding="utf-8")
    class Adapter:
        def action_catalogue(self):
            return {"verbs": {"shot": [{"name": "cam"}]}, "channels": {},
                    "expressions": [], "eases": []}
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u1", tenant_id="t1", project_id="demo",
                                      scopes=frozenset({"scripts:read"}))
    app = create_app()
    configure_celstudio_series(app, {"demo": root}, adapter=Adapter())
    app.state.execution_authenticator = Authenticator()
    response = TestClient(app).get("/api/v1/celstudio/series/demo/action-catalogue")
    assert response.status_code == 200, response.text
    assert response.json()["verbs"]["shot"][0]["name"] == "cam"
    assert app.state.celstudio_series["demo"] == root.resolve()


def test_configure_celstudio_series_rejects_non_series_directory(tmp_path):
    from cinestage.director.api import configure_celstudio_series, create_app
    app = create_app()
    with pytest.raises(ValueError, match="Not a CelStudio Series directory"):
        configure_celstudio_series(app, {"demo": tmp_path}, adapter=object())



def test_create_app_mounts_authenticated_runtime_discovery_routes():
    from cinestage.director.api import create_app
    app = create_app()
    assert app.state.runtime_adapter is not None
    paths = {route.path for route in app.routes}
    assert "/api/v1/runtime" in paths
    assert "/api/v1/runtime/health" in paths


def test_configure_runtime_adapter_accepts_remote_runtime_contract():
    from datetime import datetime, timezone
    from cinestage.director.api import configure_runtime_adapter, create_app
    from cinestage.runtime_contracts import RuntimeCapability, RuntimeDescriptor, RuntimeHealth

    class RemoteRuntime:
        def describe(self):
            return RuntimeDescriptor(
                runtime_id="cloud-worker-test", deployment="cloud_remote", version="test",
                project_format_version="celstudio-v2",
                capabilities=(RuntimeCapability("native_project_edit", True),),
            )

        def health(self):
            return RuntimeHealth(healthy=True, checked_at=datetime.now(timezone.utc).isoformat())

    app = create_app()
    remote = RemoteRuntime()
    configure_runtime_adapter(app, remote)
    assert app.state.runtime_adapter is remote
    assert app.state.runtime_adapter.describe().deployment == "cloud_remote"


def test_configure_runtime_adapter_rejects_incomplete_adapter():
    from cinestage.director.api import configure_runtime_adapter, create_app
    import pytest

    with pytest.raises(TypeError, match="RuntimeAdapter contract"):
        configure_runtime_adapter(create_app(), object())
