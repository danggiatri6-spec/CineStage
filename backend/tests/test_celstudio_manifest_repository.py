import pytest

from cinestage.celstudio.asset_manifest import CelStudioAssetManifest
from cinestage.celstudio.manifest_repository import (
    CelStudioAssetManifestConflictError,
    CelStudioAssetManifestNotFoundError,
    LocalJsonCelStudioAssetManifestRepository,
)


def _manifest(revision=1):
    return CelStudioAssetManifest(
        schema_version=1,
        project_id="project-1",
        bible_id="bible-1",
        bible_revision=revision,
        celstudio_asset_index_sha256="a" * 64,
        pins=(),
    )


def test_manifest_repository_saves_current_and_immutable_history(tmp_path):
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    first = repository.save(
        _manifest(), tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="stage-1", expected_revision=0,
    )
    second = repository.save(
        _manifest(2), tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="stage-1", expected_revision=1,
    )
    assert first.repository_revision == 1
    assert second.repository_revision == 2
    assert repository.get(
        tenant_id="tenant-1", project_id="project-1", celstudio_project_id="stage-1"
    ) == second
    assert repository.get(
        tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="stage-1", revision=1,
    ) == first


def test_manifest_repository_rejects_stale_writes(tmp_path):
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    repository.save(
        _manifest(), tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="stage-1", expected_revision=0,
    )
    with pytest.raises(CelStudioAssetManifestConflictError):
        repository.save(
            _manifest(2), tenant_id="tenant-1", project_id="project-1",
            celstudio_project_id="stage-1", expected_revision=0,
        )


def test_manifest_repository_scopes_tenant_project_and_celstudio_project(tmp_path):
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    repository.save(
        _manifest(), tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="stage-1", expected_revision=0,
    )
    for scope in (
        {"tenant_id": "tenant-2", "project_id": "project-1", "celstudio_project_id": "stage-1"},
        {"tenant_id": "tenant-1", "project_id": "project-2", "celstudio_project_id": "stage-1"},
        {"tenant_id": "tenant-1", "project_id": "project-1", "celstudio_project_id": "stage-2"},
    ):
        with pytest.raises(CelStudioAssetManifestNotFoundError):
            repository.get(**scope)


def test_manifest_repository_rejects_cross_project_manifest(tmp_path):
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    with pytest.raises(ValueError, match="authenticated project"):
        repository.save(
            CelStudioAssetManifest(
                schema_version=1, project_id="other", bible_id="bible-1",
                bible_revision=1, celstudio_asset_index_sha256="a" * 64, pins=(),
            ),
            tenant_id="tenant-1", project_id="project-1",
            celstudio_project_id="stage-1", expected_revision=0,
        )


def test_manifest_repository_rejects_invalid_history_revision(tmp_path):
    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    with pytest.raises(ValueError, match="positive integer"):
        repository.get(
            tenant_id="tenant-1", project_id="project-1",
            celstudio_project_id="stage-1", revision=0,
        )
