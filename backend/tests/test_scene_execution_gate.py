import pytest

from cinestage.execution.principal import ExecutionPrincipal
from cinestage.execution.scene_continuity import (
    SceneEntity, ScenePackage, SceneReferenceAsset, SceneVersion, ShotSceneBinding,
)
from cinestage.execution.service import ExecutionRejectedError, ExecutionService
from cinestage.execution.store import JobStore, JobConflictError
from cinestage.scenes.repository import SQLiteSceneRepository


HASH = "b" * 64


def approved_scene():
    scene = SceneEntity(scene_id="scene-1", canonical_name="Cafe",
        reference_status="approved", active_version_id="scene-v1")
    version = SceneVersion(scene_version_id="scene-v1", scene_id="scene-1",
        version_number=1, master_reference_asset_id="master", approval="approved")
    master = SceneReferenceAsset(asset_id="master", scene_id="scene-1",
        scene_version_id="scene-v1", role="master_establishing",
        uri=f"asset://sha256/{HASH}", content_sha256=HASH,
        origin="creator_upload", approval="approved")
    return ScenePackage(scene=scene, versions=(version,), reference_assets=(master,))


def test_execution_preflight_resolves_project_scene_and_snapshots_it(tmp_path):
    repository = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    package = approved_scene()
    repository.create(package, tenant_id="t1", project_id="p1")
    service = ExecutionService(JobStore(tmp_path / "jobs.sqlite3"), {})
    service.scene_repository = repository
    binding = ShotSceneBinding(
        shot_id="shot-1", scene_id="scene-1", scene_version_id="scene-v1",
        selected_reference_asset_ids=("master",), binding_origin="creator",
        binding_revision="r1",
    )
    snapshots = service._verify_scene_bindings(
        {"scene_bindings": [binding.model_dump(mode="json")],
         "shot_control_manifests": [{"shot_id": "shot-1"}]},
        tenant_id="t1", project_id="p1",
    )
    assert len(snapshots) == 1
    assert snapshots[0]["scene_revision"] == 1
    assert snapshots[0]["preflight"]["ready"] is True


def test_execution_preflight_fails_closed_for_new_scene(tmp_path):
    repository = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    package = ScenePackage(
        scene=SceneEntity(scene_id="scene-new", canonical_name="New Place"),
        versions=(SceneVersion(scene_version_id="v1", scene_id="scene-new", version_number=1),),
    )
    repository.create(package, tenant_id="t1", project_id="p1")
    service = ExecutionService(JobStore(tmp_path / "jobs.sqlite3"), {})
    service.scene_repository = repository
    binding = ShotSceneBinding(
        shot_id="shot-1", scene_id="scene-new", scene_version_id="v1",
        binding_origin="screenplay", binding_revision="r1",
    )
    with pytest.raises(ExecutionRejectedError, match="preflight failed"):
        service._verify_scene_bindings(
            {"scene_bindings": [binding.model_dump(mode="json")]},
            tenant_id="t1", project_id="p1",
        )


def test_execution_preflight_requires_repository_when_scene_bindings_exist(tmp_path):
    service = ExecutionService(JobStore(tmp_path / "jobs.sqlite3"), {})
    with pytest.raises(ExecutionRejectedError, match="registry is not configured"):
        service._verify_scene_bindings(
            {"scene_bindings": [{"shot_id": "s", "scene_id": "x"}]},
            tenant_id="t1", project_id="p1",
        )


def test_scene_binding_must_match_shot_control_manifest(tmp_path):
    repository = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    repository.create(approved_scene(), tenant_id="t1", project_id="p1")
    service = ExecutionService(JobStore(tmp_path / "jobs.sqlite3"), {})
    service.scene_repository = repository
    binding = ShotSceneBinding(
        shot_id="shot-other", scene_id="scene-1", scene_version_id="scene-v1",
        selected_reference_asset_ids=("master",), binding_origin="creator",
        binding_revision="r1",
    )
    with pytest.raises(ExecutionRejectedError, match="does not match"):
        service._verify_scene_bindings(
            {"scene_bindings": [binding.model_dump(mode="json")],
             "shot_control_manifests": [{"shot_id": "shot-1"}]},
            tenant_id="t1", project_id="p1",
        )


from datetime import datetime, timedelta, timezone
from cinestage.execution.media_resolver import ProviderMediaReference
from cinestage.execution.models import ExecutionJob, JobStatus


class SceneOnlyMediaResolver:
    def resolve_scene(self, *, reference_id, tenant_id, project_id,
                      scene_id, scene_version_id, scene_revision):
        return ProviderMediaReference(
            reference_id=reference_id, uri="https://media.example/signed/" + reference_id,
            mime_type="image/png", content_sha256=reference_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
        )


def test_worker_package_contains_signed_master_and_selected_scene_reference(tmp_path):
    repository = SQLiteSceneRepository(tmp_path / "scenes.sqlite3")
    package = approved_scene()
    repository.create(package, tenant_id="t1", project_id="p1")
    service = ExecutionService(JobStore(tmp_path / "jobs.sqlite3"), {})
    service.scene_repository = repository
    service.media_resolver = SceneOnlyMediaResolver()
    binding = ShotSceneBinding(
        shot_id="shot-1", scene_id="scene-1", scene_version_id="scene-v1",
        selected_reference_asset_ids=("master",), binding_origin="creator",
        binding_revision="r1",
    )
    prompt_package = {"scene_bindings": [binding.model_dump(mode="json")]}
    scene_context = service._verify_scene_bindings(
        prompt_package, tenant_id="t1", project_id="p1"
    )
    now = datetime.now(timezone.utc)
    job = ExecutionJob(
        job_id="job-1", tenant_id="t1", project_id="p1",
        idempotency_key="idem-1", route="video", provider_id="provider",
        model_id="model", status=JobStatus.QUEUED, input_sha256="c" * 64,
        input_snapshot={"prompt_package": prompt_package, "scene_context": list(scene_context)},
        created_at=now, updated_at=now,
    )
    resolved = service._resolve_provider_media(job)
    assert resolved["resolved_scene_references"][0]["scene_id"] == "scene-1"
    assert resolved["resolved_scene_references"][0]["references"][0]["uri"].startswith("https://")
    assert resolved["resolved_media"][0]["content_sha256"] == HASH


def test_authorization_receipt_binds_exact_scene_context_hash(tmp_path):
    store = JobStore(tmp_path / "receipts.sqlite3")
    common = dict(
        user_id="u1", revision_id="rev-1", revision_sha256="d" * 64,
        plan_sha256="e" * 64, route="video", provider_id="provider",
        model_id="model", estimated_cost=None,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        tenant_id="t1", project_id="p1",
    )
    wrong_receipt = store.issue_authorization_receipt(
        **common, scene_context_sha256="a" * 64
    )
    job_args = dict(
        user_id="u1", revision_id="rev-1", revision_sha256="d" * 64,
        plan_sha256="e" * 64, idempotency_key="wrong-scene-context",
        route="video", provider_id="provider", model_id="model",
        input_snapshot={"prompt_package": {}}, tenant_id="t1", project_id="p1",
    )
    with pytest.raises(JobConflictError, match="scene context"):
        store.create_job_with_receipt(
            receipt=wrong_receipt, **job_args, scene_context_sha256="b" * 64
        )
    good_receipt = store.issue_authorization_receipt(
        **common, scene_context_sha256="a" * 64
    )
    job, created = store.create_job_with_receipt(
        receipt=good_receipt,
        **{**job_args, "idempotency_key": "matching-scene-context"},
        scene_context_sha256="a" * 64,
    )
    assert created is True
    assert job.status == JobStatus.QUEUED
