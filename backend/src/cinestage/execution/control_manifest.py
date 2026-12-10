"""Vendor-neutral shot control manifest for AI video generation.

The manifest describes creative intent. Provider adapters must validate every
requested input against declared capabilities before submission; unsupported
controls are never silently dropped or represented as guaranteed model features.
"""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ControlModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReferenceAsset(ControlModel):
    asset_id: str = Field(min_length=1)
    role: Literal["character", "scene", "wardrobe", "prop", "style", "first_frame", "last_frame"]
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    uri: str = Field(min_length=1)
    actor_id: str | None = None
    version_id: str | None = None

    @model_validator(mode="after")
    def require_character_actor_binding(self):
        if self.role in {"character", "wardrobe"} and not (self.actor_id and self.actor_id.strip()):
            raise ValueError(f"{self.role} references must identify their actor_id")
        return self


class CameraIntent(ControlModel):
    shot_size: Literal["extreme_wide", "wide", "medium", "close_up", "extreme_close_up"] | None = None
    movement: Literal["static", "pan", "tilt", "dolly", "tracking", "handheld", "crane"] | None = None
    lens_mm: float | None = Field(default=None, gt=0, le=500)
    frame_rate: float = Field(default=24, gt=0, le=120)
    aspect_ratio: str = "16:9"

    @model_validator(mode="after")
    def validate_aspect_ratio(self):
        import re
        if re.fullmatch(r"[1-9][0-9]{0,2}:[1-9][0-9]{0,2}", self.aspect_ratio) is None:
            raise ValueError("aspect_ratio must use a positive W:H form such as 16:9")
        return self


class MotionIntent(ControlModel):
    source_asset_id: str | None = None
    description: str | None = None
    strength: float = Field(default=1.0, ge=0, le=1)


class ShotControlManifest(ControlModel):
    schema_version: Literal[1] = 1
    project_id: str = Field(min_length=1)
    episode_id: str = Field(min_length=1)
    shot_id: str = Field(min_length=1)
    duration_seconds: float = Field(gt=0, le=60)
    prompt: str = Field(min_length=1)
    negative_prompt: str = ""
    references: tuple[ReferenceAsset, ...] = ()
    camera: CameraIntent = CameraIntent()
    motion: MotionIntent = MotionIntent()
    continuity_group: str | None = None
    continuity_previous_shot_id: str | None = None
    continuity_next_shot_id: str | None = None
    required_controls: frozenset[str] = frozenset()

    @model_validator(mode="after")
    def validate_unique_assets(self):
        for asset in self.references:
            if asset.role == "character" and not (asset.actor_id and asset.actor_id.strip()):
                raise ValueError("character references must identify their actor_id")
        ids = [asset.asset_id for asset in self.references]
        if len(ids) != len(set(ids)):
            raise ValueError("reference asset IDs must be unique")
        if self.motion.source_asset_id and self.motion.source_asset_id not in ids:
            raise ValueError("motion source asset must be included in references")
        if self.continuity_group is not None and not self.continuity_group.strip():
            raise ValueError("continuity_group must be non-empty when supplied")
        if any(not item.strip() for item in self.required_controls):
            raise ValueError("required control names must be non-empty")
        linked = (self.continuity_previous_shot_id, self.continuity_next_shot_id)
        if any(value is not None and not value.strip() for value in linked):
            raise ValueError("continuity shot links must be non-empty when supplied")
        if self.shot_id in linked:
            raise ValueError("a shot cannot link to itself for continuity")
        if any(value is not None for value in linked) and not self.continuity_group:
            raise ValueError("continuity_group is required when neighboring shots are linked")
        return self
