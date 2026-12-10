"""Compile the canonical DirectorPlan into a model-specific AI video prompt.

DirectorPlan is shared with the native CelStudio compiler. This adapter is a
pure serialization step: it never invents blocking, performance, dialogue,
lighting, or sound that is absent from the approved plan.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from cinestage.director.compiler_models import DirectorPlan
from cinestage.execution.prompt_recipes import (
    CompiledPrompt,
    PromptContext,
    PromptInputMode,
    PromptRecipeRegistry,
    PromptTask,
)


def _plain(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _plain(value.model_dump(mode="json", exclude_none=True))
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    return value


def _json(value: Any) -> str | None:
    value = _plain(value)
    if value is None or value == [] or value == {}:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class DirectorPlanPromptCompiler:
    """Compile an approved, provider-neutral plan using the selected recipe."""

    def compile(
        self,
        plan: DirectorPlan,
        *,
        provider_id: str,
        model_id: str,
        task: PromptTask,
        input_mode: PromptInputMode,
        recipes: PromptRecipeRegistry,
        style_bible_id: str | None = None,
        style_bible_version: int | None = None,
        project_style_directive: str | None = None,
        shot_style_directive: str | None = None,
        lighting_intent: str | None = None,
        dialogue: str | None = None,
        sound_intent: str | None = None,
        explicit_negative_prompt: str | None = None,
    ) -> tuple[PromptContext, CompiledPrompt]:
        if not isinstance(plan, DirectorPlan):
            raise TypeError("plan must be a validated DirectorPlan")
        if not provider_id.strip() or not model_id.strip():
            raise ValueError("provider_id and model_id are required")
        if (style_bible_id is None) != (style_bible_version is None):
            raise ValueError("style bible ID and version must be supplied together")

        # Keep source facts in a stable, inspectable representation. The recipe
        # controls section order and provider-specific serialization, not meaning.
        scene = plan.scene_summary.strip() or None
        action_parts = []
        if plan.participants:
            action_parts.append("participants: " + _json(plan.participants))
        if plan.asset_references:
            action_parts.append("approved_asset_bindings: " + _json(plan.asset_references))
        for index, beat in enumerate(plan.beats):
            action_parts.append(f"beat[{index}]: " + _json(beat))
        for label, values in (
            ("blocking", plan.blocking),
            ("performance", plan.performances),
            ("interaction", plan.interactions),
            ("prop_state", plan.prop_state_events),
        ):
            encoded = _json(values)
            if encoded:
                action_parts.append(f"{label}: {encoded}")
        if plan.scene_anchors:
            action_parts.append("scene_anchors: " + _json(plan.scene_anchors))

        camera = _json(plan.camera)
        if camera:
            camera = "Approved camera plan: " + camera
        continuity_parts = list(plan.continuity_requirements)
        for constraint in plan.hard_constraints:
            continuity_parts.append("HARD constraint: " + (_json(constraint) or "{}"))
        for constraint in plan.soft_constraints:
            continuity_parts.append("Director guidance: " + (_json(constraint) or "{}"))

        reference_ids = []
        for asset in plan.asset_references:
            if asset.reference_images:
                reference_ids.extend(asset.reference_images)
        reference_description = None
        if reference_ids:
            reference_description = (
                "Use the explicitly bound reference assets as visual source of truth. "
                "Preserve identity, face, wardrobe, props, composition and established "
                "environment; do not replace or reinterpret locked visual facts. "
                "Bound reference IDs: " + ", ".join(dict.fromkeys(reference_ids))
            )

        context = PromptContext(
            task=task,
            input_mode=input_mode,
            scene=scene,
            action="\n".join(action_parts) or None,
            camera=camera,
            lighting=lighting_intent,
            style=shot_style_directive,
            dialogue=dialogue,
            sound=sound_intent,
            continuity="\n".join(continuity_parts) or None,
            reference_visual_description=reference_description,
            negative_prompt=explicit_negative_prompt,
            project_style_directive=project_style_directive,
            style_bible_id=style_bible_id,
            style_bible_version=style_bible_version,
        )
        compiled = recipes.compile(
            provider_id=provider_id, model_id=model_id, context=context
        )
        return context, compiled
