from fastapi.testclient import TestClient

from cinestage.director.api import create_app, configure_scene_services
from cinestage.execution.principal import ExecutionPrincipal
from cinestage.assets.media import LocalAssetMediaStore
from cinestage.scenes.repository import SQLiteSceneRepository


class Authenticator:
    def authenticate(self, request):
        return ExecutionPrincipal(user_id="u1", tenant_id="t1", project_id="p1",
            scopes=frozenset({"scenes:read", "scenes:write", "scenes:review"}))


def test_scene_master_reference_upload_and_human_approval(tmp_path):
    app = create_app()
    configure_scene_services(
        app, repository=SQLiteSceneRepository(tmp_path / "scenes.sqlite3"),
        media_store=LocalAssetMediaStore(tmp_path / "media"),
    )
    app.state.execution_authenticator = Authenticator()
    client = TestClient(app)
    body = {"scene": {"scene_id":"scene-new","canonical_name":"New Cafe"},
            "initial_version":{"scene_version_id":"scene-new-v1","scene_id":"scene-new","version_number":1}}
    created = client.post("/api/v1/scenes", json=body)
    assert created.status_code == 201, created.text
    upload = client.post(
        "/api/v1/scenes/scene-new/versions/scene-new-v1/references?role=master_establishing",
        content=b"\x89PNG\r\n\x1a\n" + b"valid-test-image-bytes",
        headers={"content-type":"image/png"},
    )
    assert upload.status_code == 201, upload.text
    reference = upload.json()["reference"]
    assert reference["approval"] == "pending"
    review = client.post(
        f"/api/v1/scenes/scene-new/versions/scene-new-v1/references/{reference['asset_id']}/review",
        json={"expected_revision":2,"approved":True},
    )
    assert review.status_code == 200, review.text
    package = review.json()["package"]
    assert package["scene"]["reference_status"] == "approved"
    assert package["scene"]["active_version_id"] == "scene-new-v1"
    assert package["versions"][0]["approval"] == "approved"

    preflight = client.post("/api/v1/scenes/scene-new/preflight", json={
        "shot_id": "shot-1", "scene_id": "scene-new",
        "scene_version_id": "scene-new-v1",
        "selected_reference_asset_ids": [reference["asset_id"]],
        "binding_origin": "creator", "binding_revision": "r1",
    })
    assert preflight.status_code == 200, preflight.text
    assert preflight.json()["result"]["ready"] is True

    version = client.post("/api/v1/scenes/scene-new/versions", json={
        "expected_revision": 3, "change_reason": "night exterior",
        "state": {"time_of_day": "night", "weather": "rain"},
    })
    assert version.status_code == 201, version.text
    assert version.json()["version"]["state"] == {"time_of_day": "night", "weather": "rain"}
    assert version.json()["version"]["approval"] == "draft"

    second_version_id = version.json()["version"]["scene_version_id"]
    second_upload = client.post(
        f"/api/v1/scenes/scene-new/versions/{second_version_id}/references?role=master_establishing",
        content=b"\x89PNG\r\n\x1a\n" + b"second-version-image",
        headers={"content-type":"image/png"},
    )
    assert second_upload.status_code == 201, second_upload.text
    second_reference = second_upload.json()["reference"]
    rejected = client.post(
        f"/api/v1/scenes/scene-new/versions/{second_version_id}/references/{second_reference['asset_id']}/review",
        json={"expected_revision": 5, "approved": False},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["package"]["scene"]["active_version_id"] == "scene-new-v1"
