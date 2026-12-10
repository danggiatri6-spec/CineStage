from urllib.parse import urlparse

import pytest

from cinestage.assets.media import LocalAssetMediaStore
from cinestage.assets.signed_media import SignedAssetMediaResolver
from cinestage.execution.scene_continuity import (
    SceneEntity, ScenePackage, SceneReferenceAsset, SceneVersion,
)
from cinestage.scenes.repository import SQLiteSceneRepository


PNG = b"\x89PNG\r\n\x1a\n" + b"test-png-bytes-for-scene-reference"


def test_scene_reference_signed_url_rechecks_approval_and_revision(tmp_path):
    media_store = LocalAssetMediaStore(tmp_path / "media")
    stored = media_store.put_image(PNG, mime_type="image/png")
    scene_id, version_id = "scene-1", "scene-v1"
    scene = SceneEntity(scene_id=scene_id, canonical_name="Cafe",
        reference_status="approved", active_version_id=version_id)
    version = SceneVersion(scene_version_id=version_id, scene_id=scene_id,
        version_number=1, master_reference_asset_id="master", approval="approved")
    reference = SceneReferenceAsset(asset_id="master", scene_id=scene_id,
        scene_version_id=version_id, role="master_establishing",
        uri=f"asset://sha256/{stored.content_sha256}",
        content_sha256=stored.content_sha256, origin="creator_upload", approval="approved")
    package = ScenePackage(scene=scene, versions=(version,), reference_assets=(reference,))
    repository = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    repository.create(package, tenant_id="t1", project_id="p1")

    resolver = SignedAssetMediaResolver(
        repository=None, media_store=media_store, public_base_url="https://media.example",
        signing_secret=b"x" * 32, ttl_seconds=60,
    )
    resolver.scene_repository = repository
    media = resolver.resolve_scene(
        reference_id=stored.content_sha256, tenant_id="t1", project_id="p1",
        scene_id=scene_id, scene_version_id=version_id, scene_revision=1,
    )
    token = urlparse(media.uri).path.rsplit("/", 1)[-1]
    assert resolver.read_token(token) == (PNG, "image/png")

    changed = package.model_copy(update={
        "scene": scene.model_copy(update={"reference_status": "needs_review", "active_version_id": None})
    })
    repository.save(changed, tenant_id="t1", project_id="p1", expected_revision=1)
    with pytest.raises(ValueError, match="revision is no longer approved"):
        resolver.read_token(token)
