"""Versioned, evidence-backed prompt recipes and per-model prompt compilation.

Prompt output remains structured until a provider adapter serializes it. Models may
accept a separate negative prompt, inline negative guidance, or no negative prompt.
"""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

PromptTask = Literal["text_to_video", "image_to_video", "video_to_video", "character_performance"]
PromptInputMode = Literal["text", "image", "video", "image_video"]
NegativePromptMode = Literal["separate", "inline", "unsupported"]


class PromptRecipe(BaseModel):
    """A model-scoped prompt strategy with auditable provenance."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    recipe_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    provider_id: str | None = None
    model_id: str | None = None
    task: PromptTask
    input_mode: PromptInputMode
    section_order: tuple[str, ...] = ("project_style_directive", "scene", "action", "camera", "lighting", "style", "dialogue", "sound", "continuity", "reference_visual_description")
    include_reference_visual_description: bool = True
    negative_prompt_mode: NegativePromptMode = "unsupported"
    positive_instructions: tuple[str, ...] = ()
    negative_instructions: tuple[str, ...] = ()
    source_urls: tuple[str, ...] = ()
    evidence_status: Literal["vendor_documented", "experimentally_verified", "experimental"] = "experimental"
    verified_at: str | None = None
    experiment_id: str | None = None
    priority: int = 0

    @model_validator(mode="after")
    def validate_provenance(self):
        allowed = {"scene", "action", "camera", "lighting", "style", "dialogue", "sound", "continuity", "reference_visual_description", "project_style_directive"}
        if len(self.section_order) != len(set(self.section_order)):
            raise ValueError("section_order entries must be unique")
        if any(section not in allowed for section in self.section_order):
            raise ValueError("section_order contains an unknown prompt section")
        if self.evidence_status == "vendor_documented" and not self.source_urls:
            raise ValueError("vendor-documented recipes require source_urls")
        if self.evidence_status == "experimentally_verified" and not (self.verified_at and self.experiment_id):
            raise ValueError("experimentally verified recipes require verified_at and experiment_id")
        if self.negative_prompt_mode == "unsupported" and self.negative_instructions:
            raise ValueError("negative instructions cannot be used when negative prompts are unsupported")
        return self


class PromptContext(BaseModel):
    """Structured creative intent for exactly one generated shot."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    task: PromptTask
    input_mode: PromptInputMode
    scene: str | None = None
    action: str | None = None
    camera: str | None = None
    lighting: str | None = None
    style: str | None = None
    dialogue: str | None = None
    sound: str | None = None
    continuity: str | None = None
    reference_visual_description: str | None = None
    negative_prompt: str | None = None
    project_style_directive: str | None = None
    style_bible_id: str | None = None
    style_bible_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_minimum_intent(self):
        if not any((self.scene, self.action, self.reference_visual_description)):
            raise ValueError("prompt context needs scene, action, or a reference visual description")
        return self


class CompiledPrompt(BaseModel):
    """Provider-neutral prompt package; adapters map fields to vendor payloads."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    recipe_id: str
    recipe_version: int
    provider_id: str
    model_id: str
    task: PromptTask
    input_mode: PromptInputMode
    prompt: str
    negative_prompt: str | None = None
    negative_prompt_mode: NegativePromptMode
    style_bible_id: str | None = None
    style_bible_version: int | None = None
    source_urls: tuple[str, ...]
    evidence_status: str
    omitted_sections: tuple[str, ...]


class PromptRecipeRegistry:
    """Select the most specific compatible recipe; reject ambiguous matches."""
    def __init__(self, recipes: tuple[PromptRecipe, ...] = ()):
        self._recipes: dict[str, PromptRecipe] = {}
        for recipe in recipes:
            self.register(recipe)

    def register(self, recipe: PromptRecipe) -> None:
        if recipe.recipe_id in self._recipes:
            raise ValueError(f"prompt recipe already registered: {recipe.recipe_id}")
        self._recipes[recipe.recipe_id] = recipe

    def select(self, *, provider_id: str, model_id: str, task: PromptTask,
               input_mode: PromptInputMode) -> PromptRecipe:
        candidates = [
            recipe for recipe in self._recipes.values()
            if recipe.task == task and recipe.input_mode == input_mode
            and recipe.provider_id in (None, provider_id)
            and recipe.model_id in (None, model_id)
        ]
        if not candidates:
            raise LookupError(f"no prompt recipe for {provider_id}/{model_id} {task}/{input_mode}")
        def specificity(recipe: PromptRecipe) -> tuple[int, int, int]:
            # Exact model match outranks provider-wide match; provider match
            # outranks a global recipe. Priority only breaks ties at that scope.
            scope = 2 if recipe.provider_id == provider_id and recipe.model_id == model_id else (
                1 if recipe.provider_id == provider_id else 0
            )
            return (scope, int(recipe.model_id is not None), recipe.priority)
        best = max(specificity(recipe) for recipe in candidates)
        winners = [recipe for recipe in candidates if specificity(recipe) == best]
        if len(winners) != 1:
            raise ValueError("ambiguous prompt recipes; resolve model-specific precedence")
        return winners[0]

    def compile(self, *, provider_id: str, model_id: str, context: PromptContext) -> CompiledPrompt:
        recipe = self.select(provider_id=provider_id, model_id=model_id,
                             task=context.task, input_mode=context.input_mode)
        values = context.model_dump()
        sections: list[str] = []
        omitted: list[str] = []
        if context.reference_visual_description and not recipe.include_reference_visual_description:
            omitted.append("reference_visual_description")
        for key in recipe.section_order:
            if key == "reference_visual_description" and not recipe.include_reference_visual_description:
                continue
            value = values.get(key)
            if value and isinstance(value, str) and value.strip():
                sections.append(f"{key.replace('_', ' ').title()}: {value.strip()}")
            elif key in {"scene", "action", "camera", "lighting", "style", "dialogue", "sound", "continuity", "project_style_directive"}:
                omitted.append(key)
        prompt = "\n".join(sections)
        if recipe.positive_instructions:
            prompt += ("\n" if prompt else "") + "\n".join(recipe.positive_instructions)

        negative_parts = []
        if context.negative_prompt and context.negative_prompt.strip():
            negative_parts.append(context.negative_prompt.strip())
        negative_parts.extend(recipe.negative_instructions)
        negative_prompt = "\n".join(negative_parts) or None
        if recipe.negative_prompt_mode == "inline" and negative_prompt:
            prompt += ("\n" if prompt else "") + "Avoid: " + negative_prompt
            negative_prompt = None
        elif recipe.negative_prompt_mode == "unsupported" and negative_prompt:
            omitted.append("negative_prompt")
            negative_prompt = None

        if not prompt.strip():
            raise ValueError("selected prompt recipe produced an empty prompt")
        return CompiledPrompt(
            recipe_id=recipe.recipe_id, recipe_version=recipe.version,
            provider_id=provider_id, model_id=model_id, task=context.task,
            input_mode=context.input_mode, prompt=prompt,
            negative_prompt=negative_prompt, negative_prompt_mode=recipe.negative_prompt_mode,
            style_bible_id=context.style_bible_id, style_bible_version=context.style_bible_version,
            source_urls=recipe.source_urls, evidence_status=recipe.evidence_status,
            omitted_sections=tuple(dict.fromkeys(omitted)),
        )
