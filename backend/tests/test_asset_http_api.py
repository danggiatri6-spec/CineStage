from fastapi.testclient import TestClient
import pytest

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetRecord, AssetVersion,
)
from cinestage.assets.media import LocalAssetMediaStore
from cinestage.assets.repository import LocalJsonAssetBibleRepository
from cinestage.assets.sqlite_repository import SQLiteAssetBibleRepository
from cinestage.director.api import configure_asset_services, create_app
from cinestage.execution.principal import ExecutionPrincipal


PNG = b"\x89PNG\r\n\x1a\n" + b"valid-test-image-payload"


class TestAuthenticator:
    def authenticate(self, request):
        return ExecutionPrincipal(
            user_id="user-1", tenant_id="tenant-1", project_id="project-1",
            scopes=frozenset({"assets:read", "assets:write", "assets:review", "execution:read"}),
        )


def make_bible(*, locked=False, approved=False):
    return AssetBible(
        project_id="project-1", bible_id="bible-1",
        assets=(AssetRecord(
            asset_id="asset-1", entity_id="character-1",
            kind=AssetKind.CHARACTER, canonical_name="Mina",
            versions=(AssetVersion(version_id="character-v1", version_number=1, locked=locked, approved=approved),),
            active_version_id="character-v1",
        ),),
    )


def configured_client(tmp_path):
    app = create_app()
    repository = LocalJsonAssetBibleRepository(tmp_path / "bibles")
    repository.save(make_bible(), tenant_id="tenant-1", project_id="project-1", expected_revision=0)
    configure_asset_services(
        app, repository=repository, media_store=LocalAssetMediaStore(tmp_path / "media"),
    )
    app.state.execution_authenticator = TestAuthenticator()
    return TestClient(app), repository


def test_asset_api_upload_review_and_read_flow(tmp_path):
    client, repository = configured_client(tmp_path)
    upload = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references?role=front&view=front",
        content=PNG, headers={"content-type": "image/png"},
    )
    assert upload.status_code == 201, upload.text
    uploaded = upload.json()
    assert uploaded["bible_revision"] == 2
    assert uploaded["reference"]["approved"] is False
    reference_id = uploaded["reference"]["reference_id"]
    assert client.get(f"/api/v1/assets/bibles/bible-1/media/{reference_id}").status_code == 200

    review = client.post(
        f"/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references/{reference_id}/review",
        json={"approved": True},
    )
    assert review.status_code == 200, review.text
    assert review.json()["bible_revision"] == 3

    preview = client.get(f"/api/v1/assets/bibles/bible-1/media/{reference_id}")
    assert preview.status_code == 200
    assert preview.content == PNG
    assert preview.headers["content-type"] == "image/png"
    saved = repository.get(tenant_id="tenant-1", project_id="project-1", bible_id="bible-1")
    assert saved.revision == 3
    assert saved.assets[0].versions[0].reference_images[0].approved is True


def test_asset_api_requires_trusted_identity_and_scope(tmp_path):
    app = create_app()
    client = TestClient(app)
    assert client.get("/api/v1/assets/bibles/bible-1").status_code == 401

    class ReadOnlyAuthenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(
                user_id="u", tenant_id="t", project_id="p",
                scopes=frozenset({"assets:read"}),
            )

    app.state.execution_authenticator = ReadOnlyAuthenticator()
    configure_asset_services(
        app, repository=LocalJsonAssetBibleRepository(tmp_path / "bibles"),
        media_store=LocalAssetMediaStore(tmp_path / "media"),
    )
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/a/versions/v/references?role=front",
        content=PNG, headers={"content-type": "image/png"},
    )
    assert response.status_code == 403


def test_asset_api_rejects_unsupported_mime_and_oversized_body(tmp_path):
    client, _ = configured_client(tmp_path)
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references?role=front",
        content=b"not an image", headers={"content-type": "text/plain"},
    )
    assert response.status_code == 415

    oversized = PNG + b"x" * (20 * 1024 * 1024)
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references?role=front",
        content=oversized, headers={"content-type": "image/png"},
    )
    assert response.status_code == 413


def test_asset_api_rejects_upload_to_locked_version(tmp_path):
    app = create_app()
    repository = LocalJsonAssetBibleRepository(tmp_path / "bibles")
    repository.save(
        make_bible(locked=True), tenant_id="tenant-1",
        project_id="project-1", expected_revision=0,
    )
    configure_asset_services(
        app, repository=repository, media_store=LocalAssetMediaStore(tmp_path / "media"),
    )
    app.state.execution_authenticator = TestAuthenticator()
    response = TestClient(app).post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references?role=front",
        content=PNG, headers={"content-type": "image/png"},
    )
    assert response.status_code == 422
    assert "locked asset version" in response.json()["detail"]



def test_asset_version_branch_requires_review_before_lock(tmp_path):
    client, repository = configured_client(tmp_path)
    upload = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references?role=front",
        content=PNG, headers={"content-type": "image/png"},
    )
    assert upload.status_code == 201, upload.text
    reference_id = upload.json()["reference"]["reference_id"]
    review = client.post(
        f"/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references/{reference_id}/review",
        json={"approved": True},
    )
    assert review.status_code == 200

    branched = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions",
        json={"expected_revision": 3, "description": "Updated costume"},
    )
    assert branched.status_code == 201, branched.text
    payload = branched.json()
    version = payload["version"]
    assert payload["bible_revision"] == 4
    assert version["version_number"] == 2
    assert version["source_version_id"] == "character-v1"
    assert version["approved"] is False
    assert version["locked"] is False
    assert version["reference_images"][0]["reference_id"] == reference_id
    assert version["reference_images"][0]["asset_version_id"] == version["version_id"]
    assert version["reference_images"][0]["approved"] is False

    lock_before_approval = client.post(
        f"/api/v1/assets/bibles/bible-1/assets/asset-1/versions/{version['version_id']}/status",
        json={"expected_revision": 4, "locked": True},
    )
    assert lock_before_approval.status_code == 422

    approved = client.post(
        f"/api/v1/assets/bibles/bible-1/assets/asset-1/versions/{version['version_id']}/status",
        json={"expected_revision": 4, "approved": True},
    )
    assert approved.status_code == 200, approved.text
    locked = client.post(
        f"/api/v1/assets/bibles/bible-1/assets/asset-1/versions/{version['version_id']}/status",
        json={"expected_revision": 5, "locked": True},
    )
    assert locked.status_code == 200, locked.text
    assert locked.json()["version"]["approved"] is True
    assert locked.json()["version"]["locked"] is True

    saved = repository.get(tenant_id="tenant-1", project_id="project-1", bible_id="bible-1")
    assert saved.revision == 6
    assert saved.assets[0].active_version_id == version["version_id"]


def test_asset_version_branch_rejects_stale_revision(tmp_path):
    client, _ = configured_client(tmp_path)
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions",
        json={"expected_revision": 0},
    )
    assert response.status_code == 409



def test_generation_snapshot_is_canonical_and_requires_approved_locked_assets(tmp_path):
    app = create_app()
    repository = LocalJsonAssetBibleRepository(tmp_path / "bibles")
    repository.save(
        make_bible(locked=True, approved=True), tenant_id="tenant-1",
        project_id="project-1", expected_revision=0,
    )
    configure_asset_services(
        app, repository=repository, media_store=LocalAssetMediaStore(tmp_path / "media"),
    )
    app.state.execution_authenticator = TestAuthenticator()
    client = TestClient(app)
    response = client.get("/api/v1/assets/bibles/bible-1/snapshot")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["bible_revision"] == 1
    assert payload["snapshot"]["snapshot_id"] == "bible-1:r1"
    assert len(payload["snapshot_sha256"]) == 64
    import hashlib
    import json
    canonical = json.dumps(
        payload["snapshot"], sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    assert payload["snapshot_sha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_generation_snapshot_rejects_unapproved_active_version(tmp_path):
    client, _ = configured_client(tmp_path)
    response = client.get("/api/v1/assets/bibles/bible-1/snapshot")
    assert response.status_code == 409
    assert "not generation-ready" in response.json()["detail"]



def test_generated_video_keyframe_import_creates_unapproved_asset_reference(tmp_path):
    from types import SimpleNamespace

    client, repository = configured_client(tmp_path)
    app = client.app
    import hashlib
    mp4_bytes = b"\x00\x00\x00\x18ftypisom" + b"test-video-payload"
    mp4_digest = hashlib.sha256(mp4_bytes).hexdigest()
    app.state.execution_service = SimpleNamespace(get_job=lambda job_id, principal: SimpleNamespace(
        job_id=job_id, status="succeeded",
        output={
            "asset_uri": f"asset://video/{mp4_digest}",
            "content_sha256": mp4_digest,
            "duration_seconds": 8,
            "provenance": {"review_status": "pending_review"},
        },
    ))
    app.state.generated_video_store = SimpleNamespace(read_video=lambda digest: mp4_bytes)
    jpeg = b"\xff\xd8\xffgenerated-frame\xff\xd9"
    app.state.video_keyframe_extractor = SimpleNamespace(
        extract_jpeg=lambda data, timestamp_seconds: jpeg,
    )
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references/from-job/job-123",
        json={"expected_revision": 1, "timestamp_seconds": 2.5, "role": "expression", "view": "close-up"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["review_required"] is True
    assert payload["source"]["job_id"] == "job-123"
    assert payload["source"]["video_sha256"] == mp4_digest
    assert payload["reference"]["approved"] is False
    assert payload["reference"]["role"] == "expression"
    saved = repository.get(tenant_id="tenant-1", project_id="project-1", bible_id="bible-1")
    assert saved.revision == 2
    assert saved.assets[0].versions[0].reference_images[0].approved is False


def test_generated_video_keyframe_import_rejects_non_pending_or_forged_output(tmp_path):
    from types import SimpleNamespace

    client, _ = configured_client(tmp_path)
    client.app.state.execution_service = SimpleNamespace(get_job=lambda job_id, principal: SimpleNamespace(
        job_id=job_id, status="succeeded",
        output={"asset_uri": "https://evil.example/video.mp4", "content_sha256": "b" * 64,
                "provenance": {"review_status": "approved"}},
    ))
    client.app.state.generated_video_store = SimpleNamespace(read_video=lambda digest: b"")
    client.app.state.video_keyframe_extractor = SimpleNamespace(extract_jpeg=lambda *args, **kwargs: b"")
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references/from-job/job-123",
        json={"expected_revision": 1, "timestamp_seconds": 1, "role": "front"},
    )
    assert response.status_code == 409



def test_generated_video_keyframe_import_rejects_store_bytes_with_wrong_hash(tmp_path):
    from types import SimpleNamespace
    import hashlib

    client, _ = configured_client(tmp_path)
    mp4_bytes = b"\x00\x00\x00\x18ftypisom" + b"actual-video"
    expected_digest = hashlib.sha256(b"different-video").hexdigest()
    client.app.state.execution_service = SimpleNamespace(get_job=lambda job_id, principal: SimpleNamespace(
        job_id=job_id, status="succeeded",
        output={
            "asset_uri": f"asset://video/{expected_digest}",
            "content_sha256": expected_digest,
            "provenance": {"review_status": "pending_review"},
        },
    ))
    client.app.state.generated_video_store = SimpleNamespace(read_video=lambda digest: mp4_bytes)
    client.app.state.video_keyframe_extractor = SimpleNamespace(
        extract_jpeg=lambda *args, **kwargs: pytest.fail("extractor must not run for mismatched bytes"),
    )
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references/from-job/job-123",
        json={"expected_revision": 1, "timestamp_seconds": 1, "role": "front"},
    )
    assert response.status_code == 409
    assert "SHA-256" in response.json()["detail"]



def test_generated_video_keyframe_import_rejects_oversized_store_object_before_read(tmp_path):
    from types import SimpleNamespace
    import hashlib
    from cinestage.execution.video_keyframes import FFmpegKeyframeExtractor

    client, _ = configured_client(tmp_path)
    video = b"\\x00\\x00\\x00\\x18ftypisom" + b"oversized-video"
    digest = hashlib.sha256(video).hexdigest()
    client.app.state.execution_service = SimpleNamespace(get_job=lambda job_id, principal: SimpleNamespace(
        job_id=job_id, status="succeeded",
        output={
            "asset_uri": f"asset://video/{digest}",
            "content_sha256": digest,
            "duration_seconds": 9,
            "provenance": {"review_status": "pending_review"},
        },
    ))

    class SizedStore:
        def video_size(self, requested):
            assert requested == digest
            return 1024

        def read_video(self, requested):
            pytest.fail("oversized video must be rejected before allocating its bytes")

    client.app.state.generated_video_store = SizedStore()
    client.app.state.video_keyframe_extractor = FFmpegKeyframeExtractor(max_input_bytes=32)
    response = client.post(
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/character-v1/references/from-job/job-large",
        json={"expected_revision": 1, "timestamp_seconds": 1, "role": "front"},
    )
    assert response.status_code == 413
    assert "input limit" in response.json()["detail"]


def test_generated_video_keyframe_import_is_idempotent_for_same_frame(tmp_path):
    from types import SimpleNamespace
    import hashlib

    client, repository = configured_client(tmp_path)
    video = b"\x00\x00\x00\x18ftypisom" + b"stable-video-payload"
    digest = hashlib.sha256(video).hexdigest()
    client.app.state.execution_service = SimpleNamespace(get_job=lambda job_id, principal: SimpleNamespace(
        job_id=job_id, status="succeeded",
        output={
            "asset_uri": f"asset://video/{digest}",
            "content_sha256": digest,
            "duration_seconds": 9,
            "provenance": {"review_status": "pending_review"},
        },
    ))
    client.app.state.generated_video_store = SimpleNamespace(read_video=lambda requested: video)
    frame = b"\xff\xd8\xffsame-frame\xff\xd9"
    client.app.state.video_keyframe_extractor = SimpleNamespace(
        extract_jpeg=lambda data, timestamp_seconds: frame,
    )
    path = (
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/"
        "character-v1/references/from-job/job-idempotent"
    )
    first = client.post(path, json={
        "expected_revision": 1, "timestamp_seconds": 2.0, "role": "expression",
    })
    assert first.status_code == 201, first.text
    reference_id = first.json()["reference"]["reference_id"]
    assert first.json()["bible_revision"] == 2

    retry = client.post(path, json={
        "expected_revision": 2, "timestamp_seconds": 2.0, "role": "expression",
    })
    assert retry.status_code == 201, retry.text
    assert retry.json()["reference"]["reference_id"] == reference_id
    assert retry.json()["bible_revision"] == 2
    saved = repository.get(tenant_id="tenant-1", project_id="project-1", bible_id="bible-1")
    assert saved.revision == 2
    assert len(saved.assets[0].versions[0].reference_images) == 1



def test_sqlite_backed_upload_api_uses_durable_idempotency_key(tmp_path):
    app = create_app()
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    repository.save(
        make_bible(), tenant_id="tenant-1", project_id="project-1", expected_revision=0,
    )
    configure_asset_services(
        app, repository=repository, media_store=LocalAssetMediaStore(tmp_path / "media"),
    )
    app.state.execution_authenticator = TestAuthenticator()
    client = TestClient(app)
    path = (
        "/api/v1/assets/bibles/bible-1/assets/asset-1/versions/"
        "character-v1/references?role=front&view=front"
    )
    headers = {"content-type": "image/png", "idempotency-key": "upload-api-001"}

    first = client.post(path, content=PNG, headers=headers)
    assert first.status_code == 201, first.text
    assert first.json()["bible_revision"] == 2
    assert repository.media_upload_state(
        tenant_id="tenant-1", project_id="project-1",
        bible_id="bible-1", idempotency_key="upload-api-001",
    ) == "committed"

    retry = client.post(path, content=PNG, headers=headers)
    assert retry.status_code == 201, retry.text
    assert retry.json()["bible_revision"] == 2
    assert retry.json()["reference"]["reference_id"] == first.json()["reference"]["reference_id"]

    conflict = client.post(
        path, content=PNG + b"different",
        headers={**headers, "content-type": "image/png"},
    )
    assert conflict.status_code == 409
    assert "different upload request" in conflict.json()["detail"]
