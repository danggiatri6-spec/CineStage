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
