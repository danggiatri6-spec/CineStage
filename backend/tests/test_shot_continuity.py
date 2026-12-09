import pytest

from cinestage.execution.control_manifest import ReferenceAsset, ShotControlManifest
from cinestage.execution.continuity import validate_shot_continuity


def ref(asset_id="alice-v1", version_id="v1", actor_id="alice", digest="a"):
    return ReferenceAsset(asset_id=asset_id, role="character", actor_id=actor_id,
                          version_id=version_id, content_sha256=digest * 64,
                          uri=f"project://{asset_id}.png")


def shot(shot_id, *, refs=(), group="scene-1", previous=None, following=None, episode="ep-1"):
    return ShotControlManifest(project_id="project-1", episode_id=episode, shot_id=shot_id,
                               duration_seconds=2, prompt="A dramatic scene", references=tuple(refs),
                               continuity_group=group, continuity_previous_shot_id=previous,
                               continuity_next_shot_id=following)


def test_accepts_same_character_asset_across_linked_shots():
    validate_shot_continuity([shot("s1", refs=[ref()], following="s2"),
                              shot("s2", refs=[ref()], previous="s1")])


def test_rejects_character_asset_or_version_change_inside_group():
    with pytest.raises(ValueError, match="character reference changed"):
        validate_shot_continuity([shot("s1", refs=[ref()], following="s2"),
                                  shot("s2", refs=[ref("alice-v2", "v2")], previous="s1")])


def test_allows_explicit_character_visual_change_in_another_group():
    validate_shot_continuity([shot("s1", refs=[ref()], group="before"),
                              shot("s2", refs=[ref("alice-v2", "v2")], group="after")])


def test_requires_reciprocal_immediate_neighbor_links():
    with pytest.raises(ValueError, match="immediately following"):
        validate_shot_continuity([shot("s1", following="s3"), shot("s2"), shot("s3", previous="s1")])


def test_rejects_non_reciprocal_links():
    with pytest.raises(ValueError, match="reciprocal"):
        validate_shot_continuity([shot("s1", following="s2"), shot("s2")])


def test_rejects_mixed_episode_sequence_and_duplicate_shots():
    with pytest.raises(ValueError, match="one project and episode"):
        validate_shot_continuity([shot("s1"), shot("s2", episode="ep-2")])
    with pytest.raises(ValueError, match="duplicate shot ID"):
        validate_shot_continuity([shot("s1"), shot("s1")])



def continuity_ref(asset_id, role, *, actor_id=None, version_id="v1", digest="b"):
    return ReferenceAsset(
        asset_id=asset_id, role=role, actor_id=actor_id, version_id=version_id,
        content_sha256=digest * 64, uri=f"project://{asset_id}.png",
    )


def test_rejects_wardrobe_change_for_same_actor_inside_continuity_group():
    first = continuity_ref("coat-blue", "wardrobe", actor_id="alice")
    second = continuity_ref("coat-red", "wardrobe", actor_id="alice", version_id="v2", digest="c")
    with pytest.raises(ValueError, match="wardrobe reference changed"):
        validate_shot_continuity([
            shot("s1", refs=[first], following="s2"),
            shot("s2", refs=[second], previous="s1"),
        ])


def test_rejects_scene_change_inside_continuity_group():
    first = continuity_ref("room-a", "scene")
    second = continuity_ref("room-b", "scene", version_id="v2", digest="c")
    with pytest.raises(ValueError, match="scene reference changed"):
        validate_shot_continuity([
            shot("s1", refs=[first], following="s2"),
            shot("s2", refs=[second], previous="s1"),
        ])


def test_allows_different_props_but_pins_repeated_prop_version():
    cup = continuity_ref("cup", "prop")
    book = continuity_ref("book", "prop", digest="c")
    validate_shot_continuity([
        shot("s1", refs=[cup], following="s2"),
        shot("s2", refs=[cup, book], previous="s1"),
    ])
    changed_cup = continuity_ref("cup", "prop", version_id="v2", digest="d")
    with pytest.raises(ValueError, match="prop reference changed"):
        validate_shot_continuity([
            shot("s1", refs=[cup], following="s2"),
            shot("s2", refs=[changed_cup], previous="s1"),
        ])


def test_wardrobe_reference_requires_actor_binding():
    with pytest.raises(ValueError, match="wardrobe references must identify"):
        continuity_ref("coat", "wardrobe")
