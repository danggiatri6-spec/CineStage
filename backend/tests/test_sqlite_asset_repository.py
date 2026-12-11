from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from cinestage.assets.bible import AssetBible, AssetKind, AssetRecord, AssetVersion
from cinestage.assets.repository import AssetBibleConflictError, AssetBibleNotFoundError
from cinestage.assets.sqlite_repository import SQLiteAssetBibleRepository


def bible(revision=1, description="initial"):
    return AssetBible(
        project_id="project-1",
        bible_id="bible-1",
        revision=revision,
        assets=(AssetRecord(
            asset_id="asset-1",
            entity_id="character-1",
            kind=AssetKind.CHARACTER,
            canonical_name="Mina",
            versions=(AssetVersion(
                version_id="v1", version_number=1, description=description,
            ),),
            active_version_id="v1",
        ),),
    )


def test_sqlite_repository_round_trip_and_compare_and_swap(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    saved = repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert repository.get(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
    ) == saved

    updated = bible(revision=2, description="updated")
    repository.save(
        updated, tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    with pytest.raises(AssetBibleConflictError):
        repository.save(
            bible(revision=2, description="stale"), tenant_id="tenant-a",
            project_id="project-1", expected_revision=1,
        )
    assert repository.get(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
    ).assets[0].active_version.description == "updated"


def test_sqlite_repository_isolates_tenant_and_project(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    with pytest.raises(AssetBibleNotFoundError):
        repository.get(tenant_id="tenant-b", project_id="project-1", bible_id="bible-1")
    with pytest.raises(AssetBibleNotFoundError):
        repository.get(tenant_id="tenant-a", project_id="project-2", bible_id="bible-1")


def test_sqlite_repository_rejects_invalid_revision_contract(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    with pytest.raises(ValueError, match="increment exactly once"):
        repository.save(
            bible(revision=3), tenant_id="tenant-a",
            project_id="project-1", expected_revision=0,
        )
    with pytest.raises(ValueError, match="non-negative integer"):
        repository.save(
            bible(), tenant_id="tenant-a",
            project_id="project-1", expected_revision=True,
        )


def test_two_repository_instances_cannot_overwrite_same_revision(tmp_path):
    database = tmp_path / "assets.sqlite3"
    first = SQLiteAssetBibleRepository(database)
    second = SQLiteAssetBibleRepository(database)
    first.save(bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0)

    barrier = Barrier(2)

    def update(repository, description):
        current = repository.get(
            tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        )
        candidate = current.model_copy(update={
            "revision": current.revision + 1,
            "assets": (current.assets[0].model_copy(update={
                "versions": (current.assets[0].versions[0].model_copy(
                    update={"description": description}
                ),)
            }),),
        })
        barrier.wait(timeout=5)
        try:
            repository.save(
                candidate, tenant_id="tenant-a", project_id="project-1",
                expected_revision=current.revision,
            )
            return "saved"
        except AssetBibleConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(
            lambda args: update(*args),
            ((first, "writer-a"), (second, "writer-b")),
        ))

    assert sorted(outcomes) == ["conflict", "saved"]
    final = first.get(tenant_id="tenant-a", project_id="project-1", bible_id="bible-1")
    assert final.revision == 2
    assert final.assets[0].active_version.description in {"writer-a", "writer-b"}


def test_sqlite_repository_rejects_ephemeral_memory_database():
    with pytest.raises(ValueError, match="file-backed"):
        SQLiteAssetBibleRepository(":memory:")
