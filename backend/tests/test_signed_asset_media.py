import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetRecord, AssetReferenceImage, AssetVersion, ReferenceRole,
)
from cinestage.assets.media import LocalAssetMediaStore
from cinestage.assets.repository import LocalJsonAssetBibleRepository
from cinestage.assets.signed_media import SignedAssetMediaResolver
from cinestage.director.compiler_models import AssetSnapshot
from cinestage.director.api import configure_asset_services, create_app


PNG = b"\x89PNG\r\n\x1a\n" + b"signed-provider-media"


def approved_bible(data=PNG, revision=1, approved=True):
    digest = hashlib.sha256(data).hexdigest()
    reference = AssetReferenceImage(
        reference_id=digest, asset_version_id="character-v1",
        role=ReferenceRole.IDENTITY, content_sha256=digest, approved=approved,
    )
    return AssetBible(
        project_id="project-1", bible_id="bible-1", revision=revision,
        assets=(AssetRecord(
            asset_id="asset-1", entity_id="character-1", kind=AssetKind.CHARACTER,
            canonical_name="Mina",
            versions=(AssetVersion(
                version_id="character-v1", version_number=1,
                approved=True, locked=True, reference_images=(reference,),
            ),),
            active_version_id="character-v1",
        ),),
    )


def snapshot_hash(bible):
    snapshot = AssetSnapshot.from_asset_bible(bible)
    canonical = json.dumps(snapshot.model_dump(mode="json", exclude_none=True),
        sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def setup_signed_media(tmp_path, *, approved=True):
    repository = LocalJsonAssetBibleRepository(tmp_path / "bibles")
    media_store = LocalAssetMediaStore(tmp_path / "media")
    stored = media_store.put_image(PNG, mime_type="image/png")
    bible = approved_bible(approved=approved)
    repository.save(bible, tenant_id="tenant-1", project_id="project-1", expected_revision=0)
    resolver = SignedAssetMediaResolver(
        repository=repository, media_store=media_store,
        public_base_url="https://cinestage.example",
        signing_secret=b"s" * 32, ttl_seconds=120,
    )
    return repository, media_store, resolver, stored, bible


def test_signed_resolver_issues_https_url_and_gateway_serves_bytes(tmp_path):
    repository, media_store, resolver, stored, bible = setup_signed_media(tmp_path)
    resolved = resolver.resolve(
        reference_id=stored.reference_id, tenant_id="tenant-1",
        project_id="project-1", asset_snapshot_id="bible-1:r1",
        asset_snapshot_version="1", asset_snapshot_sha256=snapshot_hash(bible),
    )
    assert resolved.uri.startswith("https://cinestage.example/api/v1/assets/provider-media/")
    assert resolved.mime_type == "image/png"
    assert resolved.content_sha256 == stored.content_sha256
    with pytest.raises(ValueError, match="SHA-256"):
        resolver.resolve(
            reference_id=stored.reference_id, tenant_id="tenant-1",
            project_id="project-1", asset_snapshot_id="bible-1:r1",
            asset_snapshot_version="1", asset_snapshot_sha256="0" * 64,
        )
    token = resolved.uri.rsplit("/", 1)[1]

    app = create_app()
    configure_asset_services(
        app, repository=repository, media_store=media_store,
        provider_media_public_base_url="https://cinestage.example",
        provider_media_signing_secret=b"s" * 32, provider_media_ttl_seconds=120,
    )
    response = TestClient(app).get(f"/api/v1/assets/provider-media/{token}")
    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["cache-control"] == "private, no-store, max-age=0"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_signed_media_url_stops_working_after_reference_revocation(tmp_path):
    repository, media_store, resolver, stored, bible = setup_signed_media(tmp_path)
    resolved = resolver.resolve(
        reference_id=stored.reference_id, tenant_id="tenant-1",
        project_id="project-1", asset_snapshot_id="bible-1:r1",
        asset_snapshot_version="1", asset_snapshot_sha256=snapshot_hash(bible),
    )
    token = resolved.uri.rsplit("/", 1)[1]
    revoked = approved_bible(revision=2, approved=False)
    repository.save(revoked, tenant_id="tenant-1", project_id="project-1", expected_revision=1)
    with pytest.raises(ValueError, match="revision"):
        resolver.read_token(token)


def test_signed_resolver_rejects_unapproved_or_wrong_snapshot(tmp_path):
    repository, media_store, resolver, stored, bible = setup_signed_media(tmp_path, approved=False)
    with pytest.raises(ValueError, match="AssetSnapshot"):
        resolver.resolve(
            reference_id=stored.reference_id, tenant_id="tenant-1",
            project_id="project-1", asset_snapshot_id="bible-1:r1",
            asset_snapshot_version="1", asset_snapshot_sha256=snapshot_hash(bible),
        )
    with pytest.raises(ValueError, match="identity/version"):
        resolver.resolve(
            reference_id=stored.reference_id, tenant_id="tenant-1",
            project_id="project-1", asset_snapshot_id="bible-1:r1",
            asset_snapshot_version="2", asset_snapshot_sha256=snapshot_hash(bible),
        )


def test_signed_media_token_rejects_tampering_and_expiry(tmp_path):
    _, _, resolver, _, _ = setup_signed_media(tmp_path)
    token = resolver.tokens.issue({"exp": 1})
    with pytest.raises(ValueError, match="expired"):
        resolver.tokens.verify(token)
    with pytest.raises(ValueError, match="signature"):
        resolver.tokens.verify(token + "x")


def test_signed_media_configuration_requires_https_and_strong_secret(tmp_path):
    repository, media_store, _, _, _ = setup_signed_media(tmp_path)
    with pytest.raises(ValueError, match="HTTPS"):
        SignedAssetMediaResolver(
            repository=repository, media_store=media_store,
            public_base_url="http://localhost",
            signing_secret=b"s" * 32,
        )
    with pytest.raises(ValueError, match="32 bytes"):
        SignedAssetMediaResolver(
            repository=repository, media_store=media_store,
            public_base_url="https://cinestage.example",
            signing_secret=b"weak",
        )
