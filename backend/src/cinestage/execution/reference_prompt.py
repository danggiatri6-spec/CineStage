"""Turn storyboard/keyframe observations into a grounded, style-aware shot prompt.

This module does not perform vision inference. A vision model or creator supplies
observations tied to exact, content-addressed manifest references; this builder
then separates locked visual facts from creative additions and produces the
existing provider-neutral PromptContext.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cinestage.execution.control_manifest import ShotControlManifest
from cinestage.execution.prompt_recipes import PromptContext
from cinestage.execution.visual_style import VisualStyleBible


class ReferenceObservation(BaseModel):
    """Structured observations produced from one exact storyboard/keyframe asset."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    asset_id: str = Field(min_length=1)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    visible_content: str = Field(min_length=1)
    composition: str | None = None
    lighting: str | None = None
    palette: str | None = None
    locked_facts: tuple[str, ...] = ()
    uncertain_details: tuple[str, ...] = ()


class ShotPromptEnhancement(BaseModel):
    """Creator-approved additions; these may elaborate but not rewrite locked facts."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    scene_context: str | None = None
    action_detail: str | None = None
    performance_detail: str | None = None
    camera_detail: str | None = None
    sound_detail: str | None = None
    creator_direction: str | None = None
    negative_constraints: tuple[str, ...] = ()

    @model_validator(mode="after")
    def reject_blank_directives(self):
        for name in ("scene_context", "action_detail", "performance_detail",
                     "camera_detail", "sound_detail", "creator_direction"):
            value = getattr(self, name)
            if value is not None and not value.strip():
                raise ValueError(f"{name} must not be blank")
        if any(not item.strip() for item in self.negative_constraints):
            raise ValueError("negative constraints must not be blank")
        return self


class ReferencePromptBuilder:
    """Build shot intent while preserving exact reference provenance and style locks."""

    def build(
        self,
        manifest: ShotControlManifest,
        *,
        task: str,
        input_mode: str,
        style_bible: VisualStyleBible,
        observations: tuple[ReferenceObservation, ...] = (),
        enhancement: ShotPromptEnhancement = ShotPromptEnhancement(),
    ) -> PromptContext:
        references = {item.asset_id: item for item in manifest.references}
        seen: set[str] = set()
        observation_lines: list[str] = []
        locked_lines: list[str] = []
        for observation in observations:
            if observation.asset_id in seen:
                raise ValueError(f"duplicate reference observation: {observation.asset_id}")
            seen.add(observation.asset_id)
            reference = references.get(observation.asset_id)
            if reference is None:
                raise ValueError(f"observation is not bound to this shot: {observation.asset_id}")
            if reference.content_sha256 != observation.content_sha256:
                raise ValueError(f"observation digest does not match reference: {observation.asset_id}")
            observation_lines.append(
                f"{reference.role} reference {reference.asset_id}: {observation.visible_content}"
            )
            if observation.composition:
                observation_lines.append(f"Composition: {observation.composition}")
            if observation.lighting:
                observation_lines.append(f"Reference lighting: {observation.lighting}")
            if observation.palette:
                observation_lines.append(f"Reference palette: {observation.palette}")
            locked_lines.extend(observation.locked_facts)

        reference_description = "\n".join(observation_lines) or None
        locked_directive = (
            "Preserve these reference-established facts; do not redesign them: "
            + "; ".join(dict.fromkeys(locked_lines))
            if locked_lines else None
        )
        scene_parts = [manifest.prompt]
        if enhancement.scene_context:
            scene_parts.append(enhancement.scene_context)
        if reference_description:
            scene_parts.append("Ground scene interpretation in the supplied references. " + reference_description)

        action_parts = [manifest.motion.description] if manifest.motion.description else []
        for value in (enhancement.action_detail, enhancement.performance_detail):
            if value:
                action_parts.append(value)

        camera_parts = []
        if manifest.camera.shot_size:
            camera_parts.append(f"Shot size: {manifest.camera.shot_size}")
        if manifest.camera.movement:
            camera_parts.append(f"Camera movement: {manifest.camera.movement}")
        if manifest.camera.lens_mm:
            camera_parts.append(f"Lens: {manifest.camera.lens_mm:g}mm")
        camera_parts.append(f"Frame rate: {manifest.camera.frame_rate:g} fps")
        camera_parts.append(f"Aspect ratio: {manifest.camera.aspect_ratio}")
        if enhancement.camera_detail:
            camera_parts.append(enhancement.camera_detail)

        lighting_parts = [item.lighting for item in observations if item.lighting]
        palette_parts = [item.palette for item in observations if item.palette]
        continuity_parts = [
            f"Continuity group: {manifest.continuity_group}"
        ] if manifest.continuity_group else []
        if manifest.continuity_previous_shot_id:
            continuity_parts.append(f"Previous shot: {manifest.continuity_previous_shot_id}")
        if manifest.continuity_next_shot_id:
            continuity_parts.append(f"Next shot: {manifest.continuity_next_shot_id}")
        continuity_parts.extend(locked_lines)
        if enhancement.creator_direction:
            continuity_parts.append("Creator direction: " + enhancement.creator_direction)

        negative_parts = [manifest.negative_prompt] if manifest.negative_prompt else []
        negative_parts.extend(style_bible.global_negative_rules)
        negative_parts.extend(enhancement.negative_constraints)

        style_parts = [style_bible.style_directive()]
        if palette_parts:
            style_parts.append("Reference palette anchors: " + "; ".join(dict.fromkeys(palette_parts)))

        dialogue = None
        sound_parts = [enhancement.sound_detail] if enhancement.sound_detail else []
        return PromptContext(
            task=task,
            input_mode=input_mode,
            scene="\n".join(scene_parts),
            action="\n".join(action_parts) or None,
            camera="\n".join(camera_parts),
            lighting="\n".join(dict.fromkeys(lighting_parts)) or None,
            style="\n".join(style_parts),
            dialogue=dialogue,
            sound="\n".join(sound_parts) or None,
            continuity="\n".join(continuity_parts) or None,
            reference_visual_description=reference_description,
            negative_prompt="\n".join(negative_parts) or None,
            project_style_directive=style_bible.style_directive(),
            style_bible_id=style_bible.bible_id,
            style_bible_version=style_bible.version,
        )
