import pytest

from cinestage.assets.bible import AssetBible, AssetKind, AssetRecord, AssetVersion
from cinestage.assets.repository import (
    AssetBibleConflictError, AssetBibleNotFoundError, LocalJsonAssetBibleRepository,
)


def bible(revision=1):
    return AssetBible(
        project_id="project-1", bible_id="bible-1", revision=revision,
        assets=(AssetRecord(
            asset_id="asset-1", entity_id="character-1",
            kind=AssetKind.CHARACTER, canonical_name="Mina",
            versions=(AssetVersion(version_id="v1", version_number=1),),
            active_version_id="v1",
        ),),
    )


def test_repository_round_trip_and_revision_guard(tmp_path):
    repository = LocalJsonAssetBibleRepository(tmp_path)
    saved = repository.save(
        bible(), tenant_id="tenant-1", project_id="project-1",
        expected_revision=0,
    )
    assert repository.get(
        tenant_id="tenant-1", project_id="project-1", bible_id="bible-1",
    ) == saved

    updated = bible(revision=2)
    repository.save(
        updated, tenant_id="tenant-1", project_id="project-1",
        expected_revision=1,
    )
    with pytest.raises(AssetBibleConflictError):
        repository.save(
            bible(revision=2), tenant_id="tenant-1", project_id="project-1",
            expected_revision=1,
        )


def test_repository_isolates_tenants_and_projects(tmp_path):
    repository = LocalJsonAssetBibleRepository(tmp_path)
    repository.save(bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0)
    with pytest.raises(AssetBibleNotFoundError):
        repository.get(tenant_id="tenant-b", project_id="project-1", bible_id="bible-1")
    with pytest.raises(AssetBibleNotFoundError):
        repository.get(tenant_id="tenant-a", project_id="project-2", bible_id="bible-1")


def test_repository_rejects_project_identity_mismatch(tmp_path):
    repository = LocalJsonAssetBibleRepository(tmp_path)
    with pytest.raises(ValueError, match="project_id"):
        repository.save(
            bible(), tenant_id="tenant-1", project_id="other-project",
            expected_revision=0,
        )
