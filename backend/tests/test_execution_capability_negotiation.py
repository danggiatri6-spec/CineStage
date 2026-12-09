import pytest

from cinestage.director.compiler_models import ProviderCapabilities
from cinestage.execution.control_manifest import (
    CameraIntent, ReferenceAsset, ShotControlManifest,
)
from cinestage.execution.capability_negotiation import negotiate_shot_controls


def _capabilities(**overrides):
    values = dict(
        provider_id="test-provider",
        model_id="video-v1",
        capability_version="2026-01",
        supported_modes=("video",),
        supported_fields=(
            "character_reference", "camera_movement", "negative_prompt",
        ),
        max_duration_seconds=12,
        supported_fps=(24,),
        supported_aspect_ratios=("16:9",),
        max_reference_images=4,
    )
    values.update(overrides)
    return ProviderCapabilities(**values)


def _manifest(**overrides):
    values = dict(
        project_id="p1",
        episode_id="e1",
        shot_id="s1",
        duration_seconds=4,
        prompt="A character walks into a room",
        references=(
            ReferenceAsset(
                asset_id="hero-v1",
                role="character",
                content_sha256="a" * 64,
                uri="asset://p1/hero-v1",
                actor_id="hero",
            ),
        ),
        camera=CameraIntent(movement="tracking"),
        negative_prompt="blur, extra limbs",
    )
    values.update(overrides)
    return ShotControlManifest(**values)


def test_negotiation_accepts_only_explicitly_declared_controls():
    decision = negotiate_shot_controls(_manifest(), _capabilities())
    assert decision.accepted is True
    assert decision.supported_controls == (
        "camera_movement", "character_reference", "negative_prompt",
    )
    assert decision.omitted_optional_controls == ()


def test_required_unsupported_control_blocks_submission():
    manifest = _manifest(
        required_controls=frozenset({"motion_reference_video"}),
    )
    decision = negotiate_shot_controls(manifest, _capabilities())
    assert decision.accepted is False
    assert decision.unsupported_required_controls == ("motion_reference_video",)


def test_optional_unsupported_control_is_reported_not_silently_dropped():
    manifest = _manifest(camera=CameraIntent(movement="tracking", lens_mm=50))
    decision = negotiate_shot_controls(manifest, _capabilities())
    assert decision.accepted is True
    assert decision.omitted_optional_controls == ("lens_mm",)
    assert any("optional control omitted: lens_mm" == item for item in decision.findings)


@pytest.mark.parametrize(
    ("capability_changes", "expected"),
    [
        ({"max_duration_seconds": 2}, "duration_seconds"),
        ({"supported_fps": (30,)}, "frame_rate"),
        ({"supported_aspect_ratios": ("9:16",)}, "aspect_ratio"),
        ({"max_reference_images": 0}, "reference_count"),
        ({"supported_modes": ("keyframe",)}, "video_generation"),
    ],
)
def test_model_limits_are_checked_before_submission(capability_changes, expected):
    decision = negotiate_shot_controls(_manifest(), _capabilities(**capability_changes))
    assert decision.accepted is False
    assert expected in decision.unsupported_required_controls


def test_unknown_model_controls_are_not_assumed_supported():
    decision = negotiate_shot_controls(
        _manifest(required_controls=frozenset({"depth_map_input"})),
        _capabilities(),
    )
    assert decision.accepted is False
    assert decision.unsupported_required_controls == ("depth_map_input",)


def test_manifest_and_capability_types_are_required():
    with pytest.raises(TypeError):
        negotiate_shot_controls({}, _capabilities())
    with pytest.raises(TypeError):
        negotiate_shot_controls(_manifest(), {})


def test_missing_model_limits_are_unknown_and_block_submission():
    undeclared = ProviderCapabilities(
        provider_id="unknown-provider",
        model_id="unknown-video",
        capability_version="1",
        supported_fields=("character_reference",),
    )
    decision = negotiate_shot_controls(_manifest(), undeclared)
    assert decision.accepted is False
    assert set(decision.unsupported_required_controls) == {
        "video_generation", "duration_seconds", "frame_rate",
        "aspect_ratio", "reference_count",
    }
