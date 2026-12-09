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
