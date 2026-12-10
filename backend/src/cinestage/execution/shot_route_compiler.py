"""Coordinate video-prompt and native-animation compilation for one shot."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cinestage.director.compiler_models import DirectorPlan
from cinestage.execution.prompt_recipes import PromptRecipeRegistry
from cinestage.execution.structured_prompt_compiler import (
    PromptCompilationResult,
    StructuredPromptCompiler,
    StructuredShotIntent,
)


@dataclass(frozen=True, slots=True)
class ShotRouteCompilation:
    shot_id: str
    prompt: PromptCompilationResult
    native_animation: Any
    shared_reference_ids: tuple[str, ...]


def validate_shared_shot_contract(
    intent: StructuredShotIntent, director_plan: DirectorPlan
) -> tuple[str, ...]:
    """Fail closed unless both routes describe the same shot and approved refs."""
    if not isinstance(intent, StructuredShotIntent):
        raise TypeError("intent must be a StructuredShotIntent")
    if not isinstance(director_plan, DirectorPlan):
        raise TypeError("director_plan must be a validated DirectorPlan")
    if director_plan.shot_id != intent.source_shot_id:
        raise ValueError("video and native routes must use the same shot_id")
    if abs(director_plan.duration_seconds - intent.duration_seconds) > 1e-6:
        raise ValueError("video and native routes must use the same shot duration")
    plan_references = {
        reference_id
        for asset in director_plan.asset_references
        for reference_id in asset.reference_images
    }
    missing = set(intent.source_reference_ids) - plan_references
    if missing:
        raise ValueError(
            "video prompt references are absent from the DirectorPlan asset snapshot: "
            + ", ".join(sorted(missing))
        )
    return tuple(sorted(set(intent.source_reference_ids)))


class ShotRouteCompiler:
    """Compile one shared shot contract into provider prompt and native Script patch.

    DirectorPlan and StructuredShotIntent are independently validated projections
    of the same creator-approved shot. This coordinator checks their shared
    identity/duration/reference invariants; it never fabricates either plan.
    """

    def __init__(
        self,
        *,
        prompt_compiler: StructuredPromptCompiler | None = None,
        native_compiler: Any,
    ) -> None:
        if not callable(getattr(native_compiler, "compile", None)):
            raise TypeError("native_compiler must expose compile()")
        self.prompt_compiler = prompt_compiler or StructuredPromptCompiler()
        self.native_compiler = native_compiler

    def compile(
        self,
        intent: StructuredShotIntent,
        director_plan: DirectorPlan,
        *,
        provider_id: str,
        model_id: str,
        recipes: PromptRecipeRegistry,
        native_base_script: dict[str, Any],
        native_mapping: Any,
        style_bible_id: str | None = None,
        style_bible_version: int | None = None,
        project_style_directive: str | None = None,
        native_adapter: Any | None = None,
        project_root: Any | None = None,
    ) -> ShotRouteCompilation:
        references = validate_shared_shot_contract(intent, director_plan)
        prompt = self.prompt_compiler.compile(
            intent, provider_id=provider_id, model_id=model_id, recipes=recipes,
            style_bible_id=style_bible_id, style_bible_version=style_bible_version,
            project_style_directive=project_style_directive,
        )
        native = self.native_compiler.compile(
            director_plan, native_base_script, native_mapping,
            native_adapter=native_adapter, project_root=project_root,
        )
        return ShotRouteCompilation(
            shot_id=intent.source_shot_id, prompt=prompt,
            native_animation=native, shared_reference_ids=references,
        )
