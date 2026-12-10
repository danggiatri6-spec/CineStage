"""Project-scoped generated-video retrieval tests."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from cinestage.director.api import create_app, configure_generated_video_store
from cinestage.execution.models import JobStatus
from cinestage.execution.principal import ExecutionPrincipal
from cinestage.execution.service import AuthorizationError
from cinestage.execution.store import JobNotFoundError
from cinestage.execution.ltx_output import LocalGeneratedVideoStore


class _Authenticator:
    def authenticate(self, request):
        return ExecutionPrincipal(
            user_id="user-1", tenant_id="tenant-1", project_id="project-1",
            scopes=frozenset({"execution:read"}),
        )


class _ExecutionService:
    def __init__(self, job=None, error=None):
        self.job, self.error = job, error

    def get_job(self, job_id, *, principal):
        assert principal.tenant_id == "tenant-1"
        assert principal.project_id == "project-1"
        if self.error:
            raise self.error
        return self.job


def _client(tmp_path, *, output=None, status=JobStatus.SUCCEEDED, error=None):
    app = create_app()
    app.state.execution_authenticator = _Authenticator()
    store = LocalGeneratedVideoStore(tmp_path / "generated")
    data = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00"
    stored = store.put_video(data, provider_id="ltx", provider_job_id="job-1")
    app.state.execution_service = _ExecutionService(
        job=SimpleNamespace(status=status, output=output or {
            "asset_uri": stored.asset_uri, "content_sha256": stored.content_sha256,
        }),
        error=error,
    )
    configure_generated_video_store(app, store)
    return TestClient(app), data, stored


def test_generated_video_is_retrieved_through_scoped_job(tmp_path):
    client, expected, stored = _client(tmp_path)
    response = client.get("/api/v1/execution/jobs/job-1/video")
    assert response.status_code == 200
    assert response.content == expected
    assert response.headers["content-type"] == "video/mp4"
    assert response.headers["cache-control"] == "private, no-store, max-age=0"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_generated_video_rejects_non_video_asset_uri(tmp_path):
    client, _, _ = _client(tmp_path, output={"asset_uri": "asset://image/" + "a" * 64})
    response = client.get("/api/v1/execution/jobs/job-1/video")
    assert response.status_code == 404


def test_generated_video_is_not_available_before_job_succeeds(tmp_path):
    client, _, _ = _client(tmp_path, status=JobStatus.RUNNING)
    response = client.get("/api/v1/execution/jobs/job-1/video")
    assert response.status_code == 409


def test_generated_video_obeys_execution_project_authorization(tmp_path):
    client, _, _ = _client(tmp_path, error=AuthorizationError("wrong project"))
    response = client.get("/api/v1/execution/jobs/job-1/video")
    assert response.status_code == 403


def test_generated_video_returns_not_found_for_missing_job(tmp_path):
    client, _, _ = _client(tmp_path, error=JobNotFoundError("missing"))
    response = client.get("/api/v1/execution/jobs/missing/video")
    assert response.status_code == 404

def test_generated_video_supports_single_byte_range_without_full_read(tmp_path):
    client, expected, _ = _client(tmp_path)
    store = client.app.state.generated_video_store

    def fail_full_read(_digest):
        raise AssertionError("range-capable stores must not read the complete video")

    store.read_video = fail_full_read
    response = client.get("/api/v1/execution/jobs/job-1/video", headers={"Range": "bytes=2-7"})
    assert response.status_code == 206
    assert response.content == expected[2:8]
    assert response.headers["content-range"] == f"bytes 2-7/{len(expected)}"
    assert response.headers["accept-ranges"] == "bytes"


def test_generated_video_rejects_unsatisfiable_range(tmp_path):
    client, expected, _ = _client(tmp_path)
    response = client.get("/api/v1/execution/jobs/job-1/video",
                          headers={"Range": f"bytes={len(expected)}-"})
    assert response.status_code == 416
    assert response.headers["content-range"] == f"bytes */{len(expected)}"
