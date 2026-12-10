import pytest
from pydantic import ValidationError

from cinestage.execution.control_manifest import (
    CameraIntent, ReferenceAsset, ShotControlManifest,
)


def test_manifest_pins_reference_identity_and_camera_intent():
    ref = ReferenceAsset(
        asset_id="hero-front", role="character", content_sha256="a" * 64,
        uri="asset://tenant/project/hero-front", actor_id="hero",
    )
    manifest = ShotControlManifest(
        project_id="p1", episode_id="e1", shot_id="s1",
        duration_seconds=4, prompt="A character enters a room",
        references=(ref,), camera=CameraIntent(shot_size="medium", movement="tracking"),
        required_controls=frozenset({"character_reference", "camera_motion"}),
    )
    assert manifest.references[0].content_sha256 == "a" * 64
    assert "camera_motion" in manifest.required_controls


def test_manifest_rejects_duplicate_or_missing_motion_references():
    ref = ReferenceAsset(asset_id="motion", role="first_frame", content_sha256="b" * 64, uri="asset://motion")
    with pytest.raises(ValidationError, match="unique"):
        ShotControlManifest(
            project_id="p", episode_id="e", shot_id="s", duration_seconds=2,
            prompt="test", references=(ref, ref),
        )
    with pytest.raises(ValidationError, match="included in references"):
        ShotControlManifest(
            project_id="p", episode_id="e", shot_id="s", duration_seconds=2,
            prompt="test", motion={"source_asset_id": "missing"},
        )


def test_continuity_links_require_group_and_cannot_self_reference():
    base = dict(project_id="p", episode_id="e", shot_id="s2", duration_seconds=2, prompt="continue")
    with pytest.raises(ValidationError, match="continuity_group"):
        ShotControlManifest(**base, continuity_previous_shot_id="s1")
    with pytest.raises(ValidationError, match="cannot link to itself"):
        ShotControlManifest(**base, continuity_group="sequence", continuity_next_shot_id="s2")
    manifest = ShotControlManifest(
        **base, continuity_group="sequence", continuity_previous_shot_id="s1",
        continuity_next_shot_id="s3",
    )
    assert manifest.continuity_previous_shot_id == "s1"
    assert manifest.continuity_next_shot_id == "s3"


def test_blank_continuity_group_and_required_control_are_rejected():
    base = dict(project_id="p", episode_id="e", shot_id="s", duration_seconds=2, prompt="shot")
    with pytest.raises(ValidationError, match="continuity_group must be non-empty"):
        ShotControlManifest(**base, continuity_group="   ")
    with pytest.raises(ValidationError, match="required control names"):
        ShotControlManifest(**base, required_controls=frozenset({"camera", "  "}))


def test_camera_aspect_ratio_and_character_actor_binding_are_required():
    with pytest.raises(ValidationError, match="positive W:H"):
        CameraIntent(aspect_ratio="wide")
    with pytest.raises(ValidationError, match="actor_id"):
        ReferenceAsset(
            asset_id="hero", role="character", content_sha256="a" * 64,
            uri="asset://hero",
        )
    assert CameraIntent(aspect_ratio="9:16").aspect_ratio == "9:16"
