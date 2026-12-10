import pytest

from cinestage.execution.prompt_recipes import PromptRecipe, PromptRecipeRegistry
from cinestage.execution.structured_prompt_compiler import (
    ActionBeat, CameraPlan, StructuredPromptCompiler, StructuredShotIntent,
)


def recipes():
    return PromptRecipeRegistry((
        PromptRecipe(
            recipe_id="generic-i2v", version=1, provider_id="test-provider",
            model_id="test-i2v", task="image_to_video", input_mode="image",
            section_order=(
                "project_style_directive", "action", "camera", "lighting",
                "style", "sound", "continuity", "reference_visual_description",
            ),
            include_reference_visual_description=True,
            evidence_status="experimental",
        ),
        PromptRecipe(
            recipe_id="generic-t2v", version=1, provider_id="test-provider",
            model_id="test-t2v", task="text_to_video", input_mode="text",
            section_order=("scene", "action", "camera", "lighting", "style", "sound", "continuity"),
            evidence_status="experimental",
        ),
    ))


def test_i2v_compiler_focuses_on_motion_and_preserves_reference_locks():
    intent = StructuredShotIntent(
        task="image_to_video", input_mode="image", duration_seconds=5,
        source_shot_id="shot-12", source_reference_ids=("keyframe-01",),
        subjects=("woman in navy jacket",),
        action_beats=(
            ActionBeat(start_seconds=0, end_seconds=2, subject="The woman",
                       action="slowly turns her head toward the window"),
            ActionBeat(start_seconds=2, end_seconds=5, subject="The woman",
                       action="takes two measured steps forward"),
        ),
        camera=CameraPlan(movement="gentle lateral tracking", movement_speed="measured"),
        locked_visual_facts=("navy jacket remains unchanged", "desk remains on frame right"),
        forbidden_changes=("do not change the woman's identity",),
        unresolved_questions=("exact window view is unclear",),
    )
    result = StructuredPromptCompiler().compile(
        intent, provider_id="test-provider", model_id="test-i2v", recipes=recipes(),
        style_bible_id="series-look", style_bible_version=2,
        project_style_directive="Unified semi-realistic 2.5D cinematic style.",
    )

    assert "Subjects:" not in (result.compiled.prompt or "")
    assert "slowly turns her head" in result.compiled.prompt
    assert "gentle lateral tracking" in result.compiled.prompt
    assert "navy jacket remains unchanged" in result.compiled.prompt
    assert "Unified semi-realistic" in result.compiled.prompt
    assert result.compiled.style_bible_version == 2
    assert any("intentionally not invented" in warning for warning in result.warnings)


def test_t2v_compiler_includes_scene_and_subject_description():
    intent = StructuredShotIntent(
        task="text_to_video", input_mode="text", duration_seconds=4,
        source_shot_id="shot-01", scene_context="A quiet subway platform at dawn.",
        subjects=("A tired commuter",),
        action_beats=(ActionBeat(
            start_seconds=0, end_seconds=4, subject="The commuter",
            action="looks up as a train approaches",
        ),),
        camera=CameraPlan(framing="medium wide", movement="slow push-in"),
        lighting_intent="Cool dawn light from the platform entrance.",
    )
    result = StructuredPromptCompiler().compile(
        intent, provider_id="test-provider", model_id="test-t2v", recipes=recipes()
    )
    assert "quiet subway platform" in result.compiled.prompt
    assert "A tired commuter" in result.compiled.prompt
    assert "slow push-in" in result.compiled.prompt


def test_action_beats_must_fit_shot_duration_and_be_ordered():
    with pytest.raises(ValueError, match="exceeds shot duration"):
        StructuredShotIntent(
            task="text_to_video", input_mode="text", duration_seconds=2,
            source_shot_id="s1", action_beats=(ActionBeat(
                start_seconds=0, end_seconds=3, subject="actor", action="walks",
            ),),
        )
    with pytest.raises(ValueError, match="ordered"):
        StructuredShotIntent(
            task="text_to_video", input_mode="text", duration_seconds=5,
            source_shot_id="s1", action_beats=(
                ActionBeat(start_seconds=2, end_seconds=3, subject="actor", action="turns"),
                ActionBeat(start_seconds=1, end_seconds=2, subject="actor", action="walks"),
            ),
        )


def test_no_unsupported_model_recipe_is_silently_selected():
    intent = StructuredShotIntent(
        task="text_to_video", input_mode="text", duration_seconds=3,
        source_shot_id="s1", scene_context="A room.",
    )
    with pytest.raises(LookupError):
        StructuredPromptCompiler().compile(
            intent, provider_id="unknown", model_id="unknown", recipes=recipes()
        )


def test_style_bible_id_and_version_must_be_paired():
    intent = StructuredShotIntent(
        task="text_to_video", input_mode="text", duration_seconds=3,
        source_shot_id="s1", scene_context="A room.",
    )
    with pytest.raises(ValueError, match="supplied together"):
        StructuredPromptCompiler().compile(
            intent, provider_id="test-provider", model_id="test-t2v",
            recipes=recipes(), style_bible_id="style-only",
        )
