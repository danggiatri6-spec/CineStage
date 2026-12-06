from cinestage.director.asset_continuity import (
    AssetContinuitySnapshot, CharacterAssetState, SceneAssetState,
    validate_asset_continuity,
)


def snapshot(shot_id, *, wardrobe="wardrobe-1", lighting="light-1", changes=()):
    return AssetContinuitySnapshot(
        shot_id=shot_id, scene_id="scene-1",
        characters=(CharacterAssetState(
            actor_id="alice", character_version_id="char-1",
            wardrobe_version_id=wardrobe, appearance_version_id="appearance-1",
        ),),
        scene=SceneAssetState(
            set_version_id="set-1", dressing_version_id="dressing-1",
            lighting_state_version_id=lighting,
        ),
        intentional_changes=changes,
    )


def test_identical_asset_states_are_continuous():
    assert validate_asset_continuity([snapshot("s1"), snapshot("s2")]) == []


def test_wardrobe_change_requires_explicit_declaration():
    findings = validate_asset_continuity([snapshot("s1"), snapshot("s2", wardrobe="wardrobe-2")])
    assert len(findings) == 1
    assert findings[0].path == "characters.alice.wardrobe_version_id"


def test_intentional_wardrobe_change_is_accepted():
    path = "characters.alice.wardrobe_version_id"
    assert validate_asset_continuity([
        snapshot("s1"), snapshot("s2", wardrobe="wardrobe-2", changes=(path,)),
    ]) == []


def test_lighting_change_requires_explicit_declaration():
    findings = validate_asset_continuity([snapshot("s1"), snapshot("s2", lighting="light-2")])
    assert any(item.path == "scene.lighting_state_version_id" for item in findings)


def test_scene_change_resets_scene_state_comparison():
    first, second = snapshot("s1"), snapshot("s2", lighting="light-2")
    second = second.model_copy(update={"scene_id": "scene-2"})
    assert validate_asset_continuity([first, second]) == []
