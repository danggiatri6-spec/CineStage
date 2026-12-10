import pytest
from cinestage.execution.scene_continuity import SceneEntity, ScenePackage, SceneVersion
from cinestage.scenes.repository import SQLiteSceneRepository, SceneConflictError, SceneNotFoundError


def package(scene_id="scene-1"):
    scene = SceneEntity(scene_id=scene_id, canonical_name="Cafe")
    version = SceneVersion(scene_version_id="v1", scene_id=scene_id, version_number=1)
    return ScenePackage(scene=scene, versions=(version,))


def test_scene_repository_create_get_and_revision_cas(tmp_path):
    repo = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    item = package()
    assert repo.create(item, tenant_id="tenant-a", project_id="project-a") == 1
    loaded, revision = repo.get_record(tenant_id="tenant-a", project_id="project-a", scene_id="scene-1")
    assert loaded == item
    assert revision == 1
    updated = item.model_copy(update={"scene": item.scene.model_copy(update={"canonical_name": "Old Cafe"})})
    assert repo.save(updated, tenant_id="tenant-a", project_id="project-a", expected_revision=1) == 2
    with pytest.raises(SceneConflictError):
        repo.save(updated, tenant_id="tenant-a", project_id="project-a", expected_revision=1)


def test_scene_repository_isolates_tenant_and_project(tmp_path):
    repo = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    repo.create(package(), tenant_id="tenant-a", project_id="project-a")
    with pytest.raises(SceneNotFoundError):
        repo.get(tenant_id="tenant-b", project_id="project-a", scene_id="scene-1")
    with pytest.raises(SceneNotFoundError):
        repo.get(tenant_id="tenant-a", project_id="project-b", scene_id="scene-1")
