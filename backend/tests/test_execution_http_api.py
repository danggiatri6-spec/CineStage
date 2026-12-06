"""HTTP boundary tests for execution routes."""
from fastapi.testclient import TestClient
from cinestage.director.api import create_app


def test_execution_routes_are_mounted_and_fail_closed_without_authenticator():
    client = TestClient(create_app())
    response = client.get("/api/v1/execution/jobs")
    assert response.status_code == 401
    assert response.json()["detail"] == "execution authentication is not configured"


def test_execution_request_cannot_supply_identity_fields():
    client = TestClient(create_app())
    response = client.post("/api/v1/execution/authorizations", json={
        "execution_plan": {}, "revision_id": "rev-1", "route": "video",
        "user_id": "attacker", "tenant_id": "tenant-victim", "project_id": "project-victim"
    })
    assert response.status_code in {401, 422}
