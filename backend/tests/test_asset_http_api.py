from fastapi.testclient import TestClient

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetRecord, AssetVersion,
)
from cinestage.assets.media import LocalAssetMediaStore
from cinestage.assets.repository import LocalJsonAssetBibleRepository
from cinestage.director.api import configure_asset_services, create_app
from cinestage.execution.principal import ExecutionPrincipal


PNG = b"\x89PNG\r\n\x1a\n" + b"valid-test-image-payload"


class TestAuthenticator:
    def authenticate(self, request):
        return ExecutionPrincipal(
            user_id="user-1", tenant_id="tenant-1", project_id="project-1",
            scopes=frozenset({"assets:read", "assets:write", "assets:review"}),
        )


def make_bible(*, locked=False):
    return AssetBible(
        project_id="project-1", bible_id="bible-1",
        assets=(AssetRecord(
            asset_id="asset-1", entity_id="character-1",
            kind=AssetKind.CHARACTER, canonical_name="Mina",
            versions=(AssetVersion(version_id="character-v1", version_number=1, locked=locked),),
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
    assert client.get(f"/api/v1/assets/bibles/bible-1/media/{reference_id}").status_code == 404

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
