"""Structured shot intent -> provider-neutral PromptContext -> model recipe.

The LLM is responsible for interpreting creator intent into StructuredShotIntent.
This module validates that structure and deterministically compiles it through the
existing versioned PromptRecipeRegistry. It does not call an LLM or a video API.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cinestage.execution.prompt_recipes import (
    CompiledPrompt,
    PromptContext,
    PromptInputMode,
    PromptRecipeRegistry,
    PromptTask,
)


class ActionBeat(BaseModel):
    """One observable action beat, ordered within the shot."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    subject: str = Field(min_length=1)
    action: str = Field(min_length=1)
    intensity: Literal["subtle", "normal", "strong"] = "normal"

    @model_validator(mode="after")
    def validate_interval(self):
        if self.end_seconds <= self.start_seconds:
            raise ValueError("action beat end_seconds must be after start_seconds")
        return self


class CameraPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    framing: str | None = None
    movement: str | None = None
    movement_speed: Literal["slow", "measured", "fast"] | None = None
    focus_behavior: str | None = None
    camera_axis: str | None = None
    focal_length_mm: float | None = Field(default=None, gt=0, le=1000)
    aperture_f_stop: float | None = Field(default=None, gt=0, le=128)
    notes: str | None = None


class SoundPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ambience: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()
    dialogue: str | None = None
    music_direction: str | None = None
    sync_to_action: bool = True


class StructuredShotIntent(BaseModel):
    """Canonical, model-independent description of a shot.

    This is the target schema for GPT structured output. Empty/unknown fields stay
    null; the model must not invent details merely to fill the schema.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    task: PromptTask
    input_mode: PromptInputMode
    duration_seconds: float = Field(gt=0, le=60)

    # Provenance links let the app trace every assertion to screenplay, creator,
    # vision observation, style bible, or a continuity rule.
    source_shot_id: str = Field(min_length=1)
    source_reference_ids: tuple[str, ...] = ()
    interpretation_notes: tuple[str, ...] = ()

    scene_context: str | None = None
    subjects: tuple[str, ...] = ()
    action_beats: tuple[ActionBeat, ...] = ()
    environment_motion: tuple[str, ...] = ()
    camera: CameraPlan = CameraPlan()
    lighting_intent: str | None = None
    style_directive: str | None = None
    dialogue: str | None = None
    sound: SoundPlan = SoundPlan()

    # Facts grounded in supplied keyframes/assets and creator decisions must be
    # preserved. Ambiguities are surfaced instead of being silently invented.
    locked_visual_facts: tuple[str, ...] = ()
    creator_constraints: tuple[str, ...] = ()
    unresolved_questions: tuple[str, ...] = ()
    forbidden_changes: tuple[str, ...] = ()


    @model_validator(mode="after")
    def validate_intent(self):
        if not (self.scene_context or self.subjects or self.action_beats or self.source_reference_ids):
            raise ValueError("shot intent needs scene, subject/action, or a bound reference")
        if len(set(self.source_reference_ids)) != len(self.source_reference_ids):
            raise ValueError("source_reference_ids must be unique")
        previous_start = -1.0
        for beat in self.action_beats:
            if beat.end_seconds > self.duration_seconds:
                raise ValueError("action beat exceeds shot duration")
            if beat.start_seconds < previous_start:
                raise ValueError("action beats must be ordered by start_seconds")
            previous_start = beat.start_seconds
        if any(not item.strip() for item in self.locked_visual_facts + self.creator_constraints + self.forbidden_changes):
            raise ValueError("constraints must not be blank")
        return self


class PromptCompilationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    intent: StructuredShotIntent
    context: PromptContext
    compiled: CompiledPrompt
    warnings: tuple[str, ...] = ()


class StructuredPromptCompiler:
    """Deterministic compiler for GPT-produced structured shot intent."""

    def compile(
        self,
        intent: StructuredShotIntent,
        *,
        provider_id: str,
        model_id: str,
        recipes: PromptRecipeRegistry,
        style_bible_id: str | None = None,
        style_bible_version: int | None = None,
        project_style_directive: str | None = None,
    ) -> PromptCompilationResult:
        if (style_bible_id is None) != (style_bible_version is None):
            raise ValueError("style bible ID and version must be supplied together")

        # For I2V, the image is the visual source of truth. Avoid re-describing
        # static content; focus the prompt on motion and only mention visual facts
        # as preservation constraints where the selected recipe supports them.
        is_i2v = intent.input_mode == "image"
        scene_parts = [] if is_i2v else [intent.scene_context] if intent.scene_context else []
        if intent.subjects and not is_i2v:
            scene_parts.append("Subjects: " + "; ".join(intent.subjects))

        action_parts = []
        for beat in intent.action_beats:
            action_parts.append(
                f"{beat.start_seconds:.2f}-{beat.end_seconds:.2f}s: "
                f"{beat.subject} {beat.action} (intensity: {beat.intensity})"
            )
        action_parts.extend(intent.environment_motion)

        camera_parts = []
        for label, value in (
            ("Framing", intent.camera.framing),
            ("Camera movement", intent.camera.movement),
            ("Movement speed", intent.camera.movement_speed),
            ("Focus behavior", intent.camera.focus_behavior),
            ("Camera axis", intent.camera.camera_axis),
            ("Focal length", f"{intent.camera.focal_length_mm:g}mm" if intent.camera.focal_length_mm else None),
            ("Aperture", f"f/{intent.camera.aperture_f_stop:g}" if intent.camera.aperture_f_stop else None),
            ("Camera notes", intent.camera.notes),
        ):
            if value:
                camera_parts.append(f"{label}: {value}")

        continuity_parts = list(intent.locked_visual_facts)
        continuity_parts.extend(intent.creator_constraints)
        if intent.forbidden_changes:
            continuity_parts.append(
                "Preserve these constraints; do not change: " + "; ".join(intent.forbidden_changes)
            )

        sound_parts = list(intent.sound.ambience) + list(intent.sound.effects)
        if intent.sound.music_direction:
            sound_parts.append("Music: " + intent.sound.music_direction)
        if intent.sound.sync_to_action:
            sound_parts.append("Synchronize sound effects to the described action beats.")

        warnings = []
        if intent.unresolved_questions:
            warnings.append("Unresolved creative details were intentionally not invented: " +
                            "; ".join(intent.unresolved_questions))
        if intent.interpretation_notes:
            warnings.append("GPT interpretation notes require review: " +
                            "; ".join(intent.interpretation_notes))

        context = PromptContext(
            task=intent.task,
            input_mode=intent.input_mode,
            scene="\n".join(scene_parts) or None,
            action="\n".join(action_parts) or None,
            camera="\n".join(camera_parts) or None,
            lighting=intent.lighting_intent,
            style=intent.style_directive,
            dialogue=intent.dialogue or intent.sound.dialogue,
            sound="\n".join(sound_parts) or None,
            continuity="\n".join(continuity_parts) or None,
            reference_visual_description=(
                "Reference images are the visual source of truth; preserve their "
                "subject identity, composition, wardrobe, props, and established style."
                if is_i2v and intent.source_reference_ids else None
            ),
            negative_prompt="\n".join(intent.forbidden_changes) or None,
            project_style_directive=project_style_directive,
            style_bible_id=style_bible_id,
            style_bible_version=style_bible_version,
        )
        compiled = recipes.compile(provider_id=provider_id, model_id=model_id, context=context)
        return PromptCompilationResult(
            intent=intent, context=context, compiled=compiled, warnings=tuple(warnings)
        )
