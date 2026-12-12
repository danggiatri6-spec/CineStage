import hashlib

import pytest

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetRecord, AssetVersion, ReferenceRole,
)
from cinestage.assets.media import LocalAssetMediaStore
from cinestage.assets.service import AssetMediaService


PNG = b"\x89PNG\r\n\x1a\n" + b"asset-reference"


def make_bible():
    return AssetBible(
        project_id="project-1",
        bible_id="bible-1",
        assets=(
            AssetRecord(
                asset_id="asset-1",
                entity_id="character-1",
                kind=AssetKind.CHARACTER,
                canonical_name="Mina",
                versions=(AssetVersion(
                    version_id="character-v1",
                    version_number=1,
                    approved=False,
                ),),
                active_version_id="character-v1",
            ),
        ),
    )


def test_upload_attaches_unapproved_reference_to_exact_asset_version(tmp_path):
    bible = make_bible()
    service = AssetMediaService(LocalAssetMediaStore(tmp_path))

    result = service.add_reference_image(
        bible,
        asset_id="asset-1",
        version_id="character-v1",
        data=PNG,
        mime_type="image/png",
        role=ReferenceRole.FRONT,
        view="front",
    )

    assert result.bible.revision == bible.revision + 1
    assert result.bible.assets[0].versions[0].reference_images == (result.reference,)
    assert result.reference.reference_id == hashlib.sha256(PNG).hexdigest()
    assert result.reference.content_sha256 == result.media.content_sha256
    assert result.reference.approved is False
    assert bible.assets[0].versions[0].reference_images == ()


def test_upload_retry_is_idempotent_and_does_not_increment_revision(tmp_path):
    service = AssetMediaService(LocalAssetMediaStore(tmp_path))
    bible = make_bible()
    first = service.add_reference_image(
        bible, asset_id="asset-1", version_id="character-v1",
        data=PNG, mime_type="image/png", role=ReferenceRole.IDENTITY,
    )
    second = service.add_reference_image(
        first.bible, asset_id="asset-1", version_id="character-v1",
        data=PNG, mime_type="image/png", role=ReferenceRole.IDENTITY,
    )

    assert second.bible.revision == first.bible.revision
    assert second.reference.reference_id == first.reference.reference_id
    assert len(second.bible.assets[0].versions[0].reference_images) == 1



def test_upload_retry_rejects_same_bytes_with_conflicting_role_or_view(tmp_path):
    service = AssetMediaService(LocalAssetMediaStore(tmp_path))
    first = service.add_reference_image(
        make_bible(), asset_id="asset-1", version_id="character-v1",
        data=PNG, mime_type="image/png", role=ReferenceRole.IDENTITY, view="front",
    )

    with pytest.raises(ValueError, match="different role or view"):
        service.add_reference_image(
            first.bible, asset_id="asset-1", version_id="character-v1",
            data=PNG, mime_type="image/png", role=ReferenceRole.FRONT, view="front",
        )

    with pytest.raises(ValueError, match="different role or view"):
        service.add_reference_image(
            first.bible, asset_id="asset-1", version_id="character-v1",
            data=PNG, mime_type="image/png", role=ReferenceRole.IDENTITY, view="profile",
        )


def test_upload_rejects_unknown_asset_or_version(tmp_path):
    service = AssetMediaService(LocalAssetMediaStore(tmp_path))
    bible = make_bible()

    with pytest.raises(KeyError, match="asset not found"):
        service.add_reference_image(
            bible, asset_id="missing", version_id="character-v1",
            data=PNG, mime_type="image/png", role=ReferenceRole.FRONT,
        )
    with pytest.raises(KeyError, match="asset version not found"):
        service.add_reference_image(
            bible, asset_id="asset-1", version_id="missing",
            data=PNG, mime_type="image/png", role=ReferenceRole.FRONT,
        )



def test_read_rejects_symlinked_content_addressed_object(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = store._path_for(stored.reference_id)
    target = tmp_path / "outside.bin"
    target.write_bytes(PNG)
    path.unlink()
    path.symlink_to(target)

    assert store.exists(stored.reference_id) is False
    with pytest.raises(OSError, match="safely"):
        store.read(stored.reference_id)


def test_read_rejects_non_regular_content_addressed_object(tmp_path):
    import os
    import stat

    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = store._path_for(stored.reference_id)
    path.unlink()
    path.mkdir()

    assert store.exists(stored.reference_id) is False
    with pytest.raises(OSError, match="regular file"):
        store.read(stored.reference_id)



def test_read_rejects_object_that_exceeds_configured_limit(tmp_path):
    store = LocalAssetMediaStore(tmp_path, max_bytes=1024)
    stored = store.put_image(PNG, mime_type="image/png")
    path = store._path_for(stored.reference_id)
    path.write_bytes(PNG + b"x" * 2048)

    with pytest.raises(OSError, match="max_bytes"):
        store.read(stored.reference_id)


def test_read_rejects_corrupted_regular_file(tmp_path):
    store = LocalAssetMediaStore(tmp_path)
    stored = store.put_image(PNG, mime_type="image/png")
    path = store._path_for(stored.reference_id)
    path.write_bytes(PNG + b"tampered")

    with pytest.raises(OSError, match="content hash mismatch"):
        store.read(stored.reference_id)
