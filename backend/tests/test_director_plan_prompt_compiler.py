from cinestage.director.compiler_models import AssetReference, DirectorPlan
from cinestage.execution.director_plan_prompt_compiler import DirectorPlanPromptCompiler
from cinestage.execution.prompt_recipes import PromptRecipe, PromptRecipeRegistry


def make_plan():
    return DirectorPlan(
        plan_version="1", compiler_version="1", intent_id="intent",
        intent_revision_id="revision", intent_sha256="a" * 64,
        task_mode="video", duration_seconds=4, fps=24,
        aspect_ratio="16:9", resolution="1080p", shot_id="shot-1",
        scene_summary="A quiet workshop at dusk.",
        participants=({"actor_id": "hero"},),
        blocking=({"actor_id": "hero", "root_transform": {"position": {"x": 1, "y": 0, "z": 2}}},),
        performances=({"actor_id": "hero", "emotional_state": "worry", "gaze_mode": "averted"},),
        interactions=(), prop_state_events=(), scene_anchors=(),
        camera={"shot_size": "CU", "movement": [{"type": "push_in"}]},
        beats=({"beat_id": "b1", "action": "looks toward the door"},),
        hard_constraints=({"constraint_id": "c1", "kind": "identity_lock"},),
        soft_constraints=(), asset_references=(), continuity_requirements=("Keep the same wardrobe.",),
    )


def test_director_plan_compiles_to_recipe_without_losing_canonical_fields():
    registry = PromptRecipeRegistry((PromptRecipe(
        recipe_id="test-i2v", version=1, provider_id="provider",
        model_id="model", task="image_to_video", input_mode="image",
        negative_prompt_mode="separate",
    ),))
    context, compiled = DirectorPlanPromptCompiler().compile(
        make_plan(), provider_id="provider", model_id="model",
        task="image_to_video", input_mode="image", recipes=registry,
        style_bible_id="bible-1", style_bible_version=3,
        project_style_directive="Unified cinematic realism.",
        lighting_intent="Soft dusk side light.",
        explicit_negative_prompt="No wardrobe changes.",
    )
    assert "looks toward the door" in context.action
    assert "gaze_mode" in context.action
    assert "hero" in context.action
    assert "asset-version-7" in context.action
    assert "shot_size" in context.camera
    assert "Keep the same wardrobe." in context.continuity
    assert "HARD constraint" in context.continuity
    assert context.reference_visual_description is None
    assert compiled.style_bible_version == 3
    assert compiled.prompt


def test_bound_reference_ids_are_preserved_as_visual_locks():
    plan = make_plan().model_copy(update={
        "asset_references": (AssetReference(
            entity_id="hero", asset_id="character-hero",
            version_id="asset-version-7", asset_type="character",
            reference_images=("ref-front", "ref-profile"),
        ),)
    })
    registry = PromptRecipeRegistry((PromptRecipe(
        recipe_id="test-i2v-ref", version=1, provider_id="provider",
        model_id="model", task="image_to_video", input_mode="image",
        negative_prompt_mode="separate",
    ),))
    context, _ = DirectorPlanPromptCompiler().compile(
        plan, provider_id="provider", model_id="model",
        task="image_to_video", input_mode="image", recipes=registry,
    )
    assert "ref-front" in context.reference_visual_description
    assert "ref-profile" in context.reference_visual_description
    assert "character-hero" in context.action
    assert "asset-version-7" in context.action
