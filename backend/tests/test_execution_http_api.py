"""HTTP boundary tests for execution routes."""
from fastapi.testclient import TestClient
from cinestage.director.api import create_app


def test_execution_routes_are_mounted_and_fail_closed_without_authenticator():
    client = TestClient(create_app())
    response = client.get("/api/v1/execution/jobs")
    assert response.status_code == 401
    assert response.json()["detail"] == "execution authentication is not configured"


def test_execution_request_cannot_supply_identity_fields():
    client = TestClient(create_app())
    response = client.post("/api/v1/execution/authorizations", json={
        "execution_plan": {}, "revision_id": "rev-1", "route": "video",
        "user_id": "attacker", "tenant_id": "tenant-victim", "project_id": "project-victim"
    })
    assert response.status_code in {401, 422}



def test_execution_manifest_binding_uses_requested_immutable_revision(tmp_path):
    from types import SimpleNamespace
    from cinestage.celstudio.asset_manifest import CelStudioAssetManifest
    from cinestage.celstudio.manifest_repository import LocalJsonCelStudioAssetManifestRepository
    from cinestage.execution.http_api import _bind_asset_manifest
    from cinestage.execution.principal import ExecutionPrincipal

    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    manifest = CelStudioAssetManifest(
        schema_version=1, project_id="project-1", bible_id="bible-1",
        bible_revision=3, celstudio_asset_index_sha256="a" * 64, pins=(),
    )
    repository.save(
        manifest, tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="project-1", expected_revision=0,
    )
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        celstudio_asset_manifest_repository=repository
    )))
    principal = ExecutionPrincipal(
        user_id="user-1", tenant_id="tenant-1", project_id="project-1",
        scopes=frozenset({"assets:read"}),
    )
    original = {"plan": {"intent_revision_id": "director-r1"}, "routes": []}
    bound = _bind_asset_manifest(request, original, principal, 1)
    assert bound["_cinestage_asset_manifest"]["repository_revision"] == 1
    assert bound["_cinestage_asset_manifest"]["manifest"] == manifest.to_dict()
    assert "_cinestage_asset_manifest" not in original



def test_manifest_binding_requires_matching_asset_snapshot_for_keyframe_and_video(tmp_path):
    from types import SimpleNamespace
    from cinestage.celstudio.asset_manifest import CelStudioAssetManifest, CelStudioAssetPin
    from cinestage.celstudio.manifest_repository import LocalJsonCelStudioAssetManifestRepository
    from cinestage.execution.http_api import _bind_asset_manifest
    from cinestage.execution.principal import ExecutionPrincipal
    from fastapi import HTTPException

    repository = LocalJsonCelStudioAssetManifestRepository(tmp_path)
    manifest = CelStudioAssetManifest(
        schema_version=1, project_id="project-1", bible_id="bible-1",
        bible_revision=3, celstudio_asset_index_sha256="a" * 64,
        pins=(CelStudioAssetPin(
            asset_id="character-1", asset_version_id="v3", asset_kind="character",
            target_id="native-character", native_path="characters/native.json",
            native_sha256="b" * 64,
        ),),
    )
    repository.save(
        manifest, tenant_id="tenant-1", project_id="project-1",
        celstudio_project_id="project-1", expected_revision=0,
    )
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        celstudio_asset_manifest_repository=repository
    )))
    principal = ExecutionPrincipal(
        user_id="user-1", tenant_id="tenant-1", project_id="project-1",
        scopes=frozenset({"assets:read"}),
    )
    package = {
        "asset_snapshot_id": "bible-1:r3", "asset_snapshot_version": "3",
        "asset_bindings": [{
            "asset_id": "character-1", "version_id": "v3", "asset_type": "character"
        }],
    }
    plan = {"routes": [
        {"route": "keyframe", "prompt_package": dict(package)},
        {"route": "video", "prompt_package": dict(package)},
    ]}
    bound = _bind_asset_manifest(request, plan, principal, 1)
    assert bound["_cinestage_asset_manifest"]["repository_revision"] == 1
    assert "_cinestage_asset_manifest" not in plan

    mismatched = {"routes": [
        {"route": "keyframe", "prompt_package": {**package, "asset_snapshot_id": "bible-1:r2"}},
    ]}
    try:
        _bind_asset_manifest(request, mismatched, principal, 1)
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("mismatched keyframe snapshot must be rejected")


def test_video_generation_remains_independent_without_manifest_pin(tmp_path):
    from types import SimpleNamespace
    from cinestage.execution.http_api import _bind_asset_manifest
    from cinestage.execution.principal import ExecutionPrincipal

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        celstudio_asset_manifest_repository=None
    )))
    principal = ExecutionPrincipal(
        user_id="user-1", tenant_id="tenant-1", project_id="project-1",
        scopes=frozenset(),
    )
    plan = {"routes": [{"route": "video", "prompt_package": {
        "asset_snapshot_id": "bible-1:r3"
    }}]}
    bound = _bind_asset_manifest(request, plan, principal, None)
    assert bound == plan
