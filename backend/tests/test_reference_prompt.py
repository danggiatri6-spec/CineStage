import pytest

from cinestage.execution.control_manifest import ReferenceAsset, ShotControlManifest, CameraIntent, MotionIntent
from cinestage.execution.reference_prompt import (
    ReferenceObservation, ReferencePromptBuilder, ShotPromptEnhancement,
)
from cinestage.execution.visual_style import VisualStyleBible


def style():
    return VisualStyleBible(
        bible_id="series", version=4, name="Series look",
        visual_medium="2.5D cinematic animation", realism_level="semi-realistic",
        palette_family="teal and amber", lighting_language="soft motivated light",
        material_language="matte cinematic materials", linework="subtle contours",
        camera_language="restrained camera", rendering_language="unified 2.5D render",
        global_positive_rules=("Keep character identity stable.",),
        global_negative_rules=("No random costume changes.",),
    )


def manifest():
    ref = ReferenceAsset(
        asset_id="keyframe-01", role="first_frame", content_sha256="a" * 64,
        uri="asset://sha256/" + "a" * 64,
    )
    return ShotControlManifest(
        project_id="p", episode_id="e", shot_id="s1", duration_seconds=4,
        prompt="A woman stands beside the office desk.",
        references=(ref,),
        camera=CameraIntent(shot_size="medium", movement="tracking", frame_rate=24),
        motion=MotionIntent(description="She turns and walks toward the door."),
        continuity_group="office-scene",
    )


def test_builder_adds_detail_without_losing_reference_and_style_contract():
    result = ReferencePromptBuilder().build(
        manifest(), task="image_to_video", input_mode="image", style_bible=style(),
        observations=(ReferenceObservation(
            asset_id="keyframe-01", content_sha256="a" * 64,
            visible_content="woman in a navy jacket, desk on frame right",
            composition="medium shot, door in background",
            locked_facts=("navy jacket remains unchanged", "desk stays on frame right"),
        ),),
        enhancement=ShotPromptEnhancement(
            action_detail="Her turn begins with the shoulders, then hips and feet.",
            performance_detail="Her expression shifts from tense to determined.",
            camera_detail="Smooth lateral follow, no abrupt reframing.",
        ),
    )
    assert "navy jacket remains unchanged" in result.continuity
    assert "shoulders, then hips" in result.action
    assert "Smooth lateral follow" in result.camera
    assert result.style_bible_id == "series"
    assert result.style_bible_version == 4
    assert "No random costume changes." in result.negative_prompt


def test_observation_must_match_exact_reference_digest():
    with pytest.raises(ValueError, match="digest"):
        ReferencePromptBuilder().build(
            manifest(), task="image_to_video", input_mode="image", style_bible=style(),
            observations=(ReferenceObservation(
                asset_id="keyframe-01", content_sha256="b" * 64,
                visible_content="a woman in an office",
            ),),
        )


def test_unbound_observation_is_rejected():
    with pytest.raises(ValueError, match="not bound"):
        ReferencePromptBuilder().build(
            manifest(), task="image_to_video", input_mode="image", style_bible=style(),
            observations=(ReferenceObservation(
                asset_id="unknown", content_sha256="a" * 64,
                visible_content="unbound image",
            ),),
        )


def test_uncertain_visual_details_are_not_promoted_to_constraints():
    result = ReferencePromptBuilder().build(
        manifest(), task="image_to_video", input_mode="image", style_bible=style(),
        observations=(ReferenceObservation(
            asset_id="keyframe-01", content_sha256="a" * 64,
            visible_content="a woman near a desk",
            uncertain_details=("possibly holding a phone",),
        ),),
    )
    assert "possibly holding a phone" not in (result.scene or "")
