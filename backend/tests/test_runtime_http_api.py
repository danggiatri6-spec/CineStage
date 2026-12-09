from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cinestage.execution.principal import ExecutionPrincipal
from cinestage.local_runtime import LocalRuntimeAdapter
from cinestage.runtime_contracts import RuntimeCapability, RuntimeDescriptor, RuntimeHealth
from cinestage.runtime_http_api import router


class Authenticator:
    def __init__(self, scopes=frozenset({"scripts:read"})):
        self.scopes = scopes

    def authenticate(self, _request):
        return ExecutionPrincipal(
            user_id="user-1", tenant_id="tenant-1", project_id="project-1",
            scopes=self.scopes,
        )


class HealthyRuntime:
    def describe(self):
        return RuntimeDescriptor(
            runtime_id="desktop-test", deployment="desktop_local", version="test",
            project_format_version="celstudio-v2",
            capabilities=(
                RuntimeCapability("native_project_edit", True),
                RuntimeCapability("native_render", True),
                RuntimeCapability("native_audio", True),
                RuntimeCapability("native_mp4_export", True),
            ),
        )

    def health(self):
        return RuntimeHealth(healthy=True, checked_at=datetime.now(timezone.utc).isoformat())


class UnhealthyRuntime:
    def describe(self):
        return HealthyRuntime().describe()

    def health(self):
        return RuntimeHealth(
            healthy=False, checked_at=datetime.now(timezone.utc).isoformat(),
            message="CelStudio project runtime is unavailable",
        )


def _client(adapter=None, *, authenticated=True, scopes=frozenset({"scripts:read"})):
    app = FastAPI()
    app.include_router(router)
    if adapter is not None:
        app.state.runtime_adapter = adapter
    if authenticated:
        app.state.execution_authenticator = Authenticator(scopes)
    return TestClient(app)


def test_runtime_descriptor_requires_auth_and_returns_capability_contract():
    response = _client(HealthyRuntime()).get("/api/v1/runtime")
    assert response.status_code == 200
    body = response.json()
    assert body["deployment"] == "desktop_local"
    assert body["engine_id"] == "celstudio"
    assert {item["name"] for item in body["capabilities"]} >= {
        "native_project_edit", "native_render", "native_audio", "native_mp4_export"
    }


def test_runtime_descriptor_requires_read_scope():
    response = _client(HealthyRuntime(), scopes=frozenset()).get("/api/v1/runtime")
    assert response.status_code == 403


def test_runtime_api_fails_closed_without_auth_or_adapter():
    assert _client(authenticated=False).get("/api/v1/runtime").status_code == 401
    assert _client().get("/api/v1/runtime").status_code == 503


def test_runtime_health_returns_503_when_engine_is_unhealthy():
    response = _client(UnhealthyRuntime()).get("/api/v1/runtime/health")
    assert response.status_code == 503
    assert response.json()["detail"] == "CelStudio project runtime is unavailable"


def test_runtime_health_reports_healthy_runtime():
    response = _client(HealthyRuntime()).get("/api/v1/runtime/health")
    assert response.status_code == 200
    assert response.json()["healthy"] is True
