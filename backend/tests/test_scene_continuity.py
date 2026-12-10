import pytest

from cinestage.execution.scene_continuity import (
    SceneEntity, ScenePackage, SceneReferenceAsset, SceneVersion,
    ShotSceneBinding, preflight_scene_binding,
)


HASH = "a" * 64


def approved_package():
    scene = SceneEntity(
        scene_id="scene-house-001", canonical_name="Old House",
        aliases=("the house",), reference_status="approved",
        active_version_id="scene-house-v1",
    )
    version = SceneVersion(
        scene_version_id="scene-house-v1", scene_id=scene.scene_id,
        version_number=1, master_reference_asset_id="asset-master",
        identity_anchors=("front door is centered", "staircase on frame left"),
        fixed_elements=("oak dining table",), approval="approved",
    )
    master = SceneReferenceAsset(
        asset_id="asset-master", scene_id=scene.scene_id,
        scene_version_id=version.scene_version_id, role="master_establishing",
        uri="asset://sha256/" + HASH, content_sha256=HASH,
        origin="creator_upload", approval="approved",
    )
    angle = SceneReferenceAsset(
        asset_id="asset-kitchen-angle", scene_id=scene.scene_id,
        scene_version_id=version.scene_version_id, role="view_angle",
        uri="asset://sha256/" + HASH, content_sha256=HASH,
        origin="creator_upload", approval="approved", viewpoint="kitchen looking toward entrance",
    )
    return ScenePackage(scene=scene, versions=(version,), reference_assets=(master, angle))


def binding(**overrides):
    values = dict(
        shot_id="shot-010", scene_id="scene-house-001",
        scene_version_id="scene-house-v1",
        selected_reference_asset_ids=("asset-master", "asset-kitchen-angle"),
        binding_origin="screenplay", binding_revision="r1",
    )
    values.update(overrides)
    return ShotSceneBinding(**values)


def test_approved_scene_and_same_version_references_pass_preflight():
    result = preflight_scene_binding(approved_package(), binding())
    assert result.ready
    assert result.blockers == ()
    assert result.resolved_scene_id == "scene-house-001"


def test_new_scene_without_approved_master_is_blocked():
    package = approved_package().model_copy(update={
        "scene": SceneEntity(scene_id="scene-new", canonical_name="New Place"),
    })
    result = preflight_scene_binding(package, binding(scene_id="scene-new"))
    assert not result.ready
    assert any("not approved" in item for item in result.blockers)
    assert any("belongs to a different scene" in item for item in result.blockers)


def test_pending_view_reference_blocks_formal_generation():
    package = approved_package()
    pending = package.reference_assets[1].model_copy(update={"approval": "pending"})
    package = package.model_copy(update={"reference_assets": (package.reference_assets[0], pending)})
    result = preflight_scene_binding(package, binding(selected_reference_asset_ids=("asset-kitchen-angle",)))
    assert not result.ready
    assert any("not approved" in item for item in result.blockers)


def test_reference_from_another_scene_or_version_is_rejected():
    package = approved_package()
    foreign = package.reference_assets[1].model_copy(update={"scene_id": "scene-other"})
    package = package.model_copy(update={"reference_assets": (package.reference_assets[0], foreign)})
    result = preflight_scene_binding(package, binding(selected_reference_asset_ids=("asset-kitchen-angle",)))
    assert not result.ready
    assert any("another scene" in item for item in result.blockers)


def test_missing_master_reference_blocks_even_if_angle_exists():
    package = approved_package()
    version = package.versions[0].model_copy(update={"master_reference_asset_id": None})
    package = package.model_copy(update={"versions": (version,)})
    result = preflight_scene_binding(package, binding(selected_reference_asset_ids=("asset-kitchen-angle",)))
    assert not result.ready
    assert any("no master reference" in item for item in result.blockers)


def test_duplicate_scene_asset_ids_are_rejected():
    package = approved_package()
    with pytest.raises(ValueError, match="IDs must be unique"):
        ScenePackage(
            scene=package.scene, versions=package.versions,
            reference_assets=(package.reference_assets[0], package.reference_assets[0]),
        )


def test_same_name_does_not_make_two_scenes_the_same_entity():
    first = SceneEntity(scene_id="scene-a", canonical_name="The Cafe")
    second = SceneEntity(scene_id="scene-b", canonical_name="The Cafe")
    assert first.scene_id != second.scene_id


def test_required_viewpoint_must_be_selected_and_approved():
    package = approved_package()
    result = preflight_scene_binding(
        package,
        binding(
            selected_reference_asset_ids=("asset-kitchen-angle",),
            required_viewpoint="kitchen looking toward entrance",
        ),
    )
    assert result.ready
    blocked = preflight_scene_binding(
        package,
        binding(selected_reference_asset_ids=("asset-master",),
                required_viewpoint="kitchen looking toward entrance"),
    )
    assert not blocked.ready
    assert any("required scene viewpoint" in item for item in blocked.blockers)


def test_scene_state_binding_must_match_version_state():
    package = approved_package()
    version = package.versions[0].model_copy(update={"state_id": "state-night"})
    package = package.model_copy(update={"versions": (version,)})
    result = preflight_scene_binding(package, binding(scene_state_id="state-day"))
    assert not result.ready
    assert any("scene state does not match" in item for item in result.blockers)
