import pytest
from pydantic import ValidationError

from cinestage.execution.prompt_recipes import (
    PromptContext, PromptRecipe, PromptRecipeRegistry,
)


def test_image_to_video_recipe_can_focus_on_motion_and_omit_reference_appearance():
    recipe = PromptRecipe(
        recipe_id="runway-gen4-image-motion", version=1,
        provider_id="runway", model_id="gen4",
        task="image_to_video", input_mode="image",
        include_reference_visual_description=False,
        section_order=("action", "camera", "sound"),
        positive_instructions=("Use concrete physical movement.",),
        source_urls=("https://help.runwayml.com/hc/en-us/articles/39789879462419-Gen-4-Video-Prompting-Guide",),
        evidence_status="vendor_documented",
    )
    context = PromptContext(
        task="image_to_video", input_mode="image",
        reference_visual_description="A woman in a red coat beside a window",
        action="She turns toward the window and slowly raises her right hand",
        camera="Locked medium shot",
    )
    compiled = PromptRecipeRegistry((recipe,)).compile(
        provider_id="runway", model_id="gen4", context=context,
    )
    assert "Action:" in compiled.prompt
    assert "Camera:" in compiled.prompt
    assert "woman in a red coat" not in compiled.prompt
    assert "reference_visual_description" in compiled.omitted_sections
    assert compiled.evidence_status == "vendor_documented"


def test_model_specific_recipe_wins_over_provider_wide_recipe():
    general = PromptRecipe(
        recipe_id="general", version=1, provider_id="kling",
        task="text_to_video", input_mode="text",
    )
    specific = PromptRecipe(
        recipe_id="kling-v3", version=1, provider_id="kling", model_id="video-3",
        task="text_to_video", input_mode="text",
    )
    selected = PromptRecipeRegistry((general, specific)).select(
        provider_id="kling", model_id="video-3",
        task="text_to_video", input_mode="text",
    )
    assert selected.recipe_id == "kling-v3"


def test_ambiguous_equal_specificity_recipes_fail_closed():
    first = PromptRecipe(
        recipe_id="one", version=1, provider_id="vendor",
        task="text_to_video", input_mode="text",
    )
    second = PromptRecipe(
        recipe_id="two", version=1, provider_id="vendor",
        task="text_to_video", input_mode="text",
    )
    with pytest.raises(ValueError, match="ambiguous"):
        PromptRecipeRegistry((first, second)).select(
            provider_id="vendor", model_id="unknown",
            task="text_to_video", input_mode="text",
        )


def test_documented_and_verified_recipes_require_provenance():
    with pytest.raises(ValidationError, match="source_urls"):
        PromptRecipe(
            recipe_id="missing-source", version=1,
            task="text_to_video", input_mode="text",
            evidence_status="vendor_documented",
        )
    with pytest.raises(ValidationError, match="experiment_id"):
        PromptRecipe(
            recipe_id="missing-experiment", version=1,
            task="text_to_video", input_mode="text",
            evidence_status="experimentally_verified",
        )


def test_context_rejects_empty_shot_intent():
    with pytest.raises(ValidationError, match="needs scene, action"):
        PromptContext(task="text_to_video", input_mode="text")
