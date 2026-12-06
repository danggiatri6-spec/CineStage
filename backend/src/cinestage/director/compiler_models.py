"""Typed, provider-neutral models for Director Plan compilation."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class CompilerModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class AssetBinding(CompilerModel):
    entity_id: str = Field(min_length=1)
    asset_id: str = Field(min_length=1)
    version_id: str = Field(min_length=1)
    asset_type: Literal["character", "environment", "prop", "wardrobe", "other"]
    name: str = Field(min_length=1)
    description: str = ""
    content_hash: str | None = None
    reference_images: tuple[str, ...] = ()

class AssetSnapshot(CompilerModel):
    snapshot_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    assets: tuple[AssetBinding, ...] = ()
    environment_asset_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    @model_validator(mode="after")
    def unique_entities(self):
        ids = [a.entity_id for a in self.assets]
        if len(ids) != len(set(ids)):
            raise ValueError("asset snapshot entity_id values must be unique")
        if self.environment_asset_id and self.environment_asset_id not in ids:
            raise ValueError("environment_asset_id must resolve to an asset in this snapshot")
        return self

    @classmethod
    def from_asset_bible(cls, bible: Any) -> "AssetSnapshot":
        """Build an immutable compiler snapshot from an approved, locked AssetBible.

        Only approved reference images are exposed to generation providers. The
        AssetBible remains the source of truth; this is a frozen projection.
        """
        from cinestage.assets.bible import AssetBible, AssetKind

        if not isinstance(bible, AssetBible):
            raise TypeError("bible must be an AssetBible")
        bible.require_generation_ready()
        bindings = []
        environments = []
        for asset in bible.assets:
            version = asset.active_version
            if version is None:  # guarded by require_generation_ready
                continue
            kind = asset.kind.value
            bindings.append(AssetBinding(
                entity_id=asset.entity_id,
                asset_id=asset.asset_id,
                version_id=version.version_id,
                asset_type=kind,
                name=asset.canonical_name,
                description=version.description or asset.description,
                content_hash=version.content_sha256,
                reference_images=tuple(
                    ref.reference_id for ref in version.reference_images if ref.approved
                ),
            ))
            if asset.kind == AssetKind.ENVIRONMENT:
                environments.append(asset.entity_id)
        if len(environments) > 1:
            raise ValueError("AssetBible has multiple environment assets; select one environment explicitly")
        return cls(
            snapshot_id=f"{bible.bible_id}:r{bible.revision}",
            version=str(bible.revision),
            assets=tuple(bindings),
            environment_asset_id=environments[0] if environments else None,
            metadata={"project_id": bible.project_id, "bible_id": bible.bible_id},
        )

class ProviderCapabilities(CompilerModel):
    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    capability_version: str = Field(min_length=1)
    supported_modes: tuple[Literal["keyframe", "video"], ...] = ("keyframe", "video")
    supported_fields: tuple[str, ...] = ()
    unsupported_fields: tuple[str, ...] = ()
    max_duration_seconds: float | None = Field(default=None, gt=0)
    min_duration_seconds: float | None = Field(default=None, gt=0)
    supported_fps: tuple[float, ...] = ()
    supported_aspect_ratios: tuple[str, ...] = ()
    supported_resolutions: tuple[str, ...] = ()
    max_reference_images: int | None = Field(default=None, ge=0)
    supports_negative_prompt: bool = True
    supports_camera_motion: bool = True
    supports_character_references: bool = True
    supports_environment_references: bool = True
    supports_multi_character: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)
    @model_validator(mode="after")
    def valid_duration_range(self):
        if self.min_duration_seconds is not None and self.max_duration_seconds is not None and self.min_duration_seconds > self.max_duration_seconds:
            raise ValueError("min_duration_seconds cannot exceed max_duration_seconds")
        if len(set(self.supported_modes)) != len(self.supported_modes):
            raise ValueError("supported_modes must be unique")
        return self

class CompilationRequest(CompilerModel):
    mode: Literal["keyframe", "video", "hybrid"]
    scene_id: str | None = None
    shot_id: str | None = None
    duration_seconds: float | None = Field(default=None, gt=0)
    fps: float | None = Field(default=None, gt=0)
    aspect_ratio: str = "16:9"
    resolution: str = "1080p"
    keyframe_count: int = Field(default=1, ge=1, le=120)
    include_animation_stage: bool = False
    positive_prompt_notes: tuple[str, ...] = ()
    negative_prompt_notes: tuple[str, ...] = ()
    @model_validator(mode="after")
    def stage_only_for_hybrid(self):
        if self.include_animation_stage and self.mode != "hybrid":
            raise ValueError("Animation Stage is only available in hybrid mode")
        return self

class CapabilityFinding(CompilerModel):
    code: str
    severity: Literal["warning", "degraded", "unsupported", "requires_director_review"]
    path: str
    message: str
    blocking: bool = False

class AssetReference(CompilerModel):
    entity_id: str
    asset_id: str
    version_id: str
    asset_type: str
    content_hash: str | None = None
    reference_images: tuple[str, ...] = ()

class DirectorPlan(CompilerModel):
    plan_version: str
    compiler_version: str
    intent_id: str
    intent_revision_id: str
    intent_sha256: str
    task_mode: Literal["keyframe", "video", "hybrid"]
    duration_seconds: float
    fps: float
    aspect_ratio: str
    resolution: str
    scene_id: str | None = None
    shot_id: str | None = None
    scene_summary: str
    participants: tuple[dict[str, Any], ...]
    blocking: tuple[dict[str, Any], ...]
    performances: tuple[dict[str, Any], ...]
    interactions: tuple[dict[str, Any], ...]
    prop_state_events: tuple[dict[str, Any], ...]
    scene_anchors: tuple[dict[str, Any], ...]
    camera: dict[str, Any]
    beats: tuple[dict[str, Any], ...]
    hard_constraints: tuple[dict[str, Any], ...]
    soft_constraints: tuple[dict[str, Any], ...]
    asset_references: tuple[AssetReference, ...]
    continuity_requirements: tuple[str, ...]
    findings: tuple[CapabilityFinding, ...] = ()

class PromptPackage(CompilerModel):
    package_version: str
    compiler_version: str
    prompt_template_version: str
    provider_id: str
    model_id: str
    capability_version: str
    task_mode: Literal["keyframe", "video", "hybrid"]
    route: Literal["keyframe", "video"]
    intent_id: str
    intent_revision_id: str
    intent_sha256: str
    asset_snapshot_id: str
    asset_snapshot_version: str
    asset_snapshot_sha256: str
    positive_prompt: str
    negative_prompt: str
    task_parameters: dict[str, Any]
    asset_bindings: tuple[AssetReference, ...]
    applied_director_fields: tuple[str, ...]
    findings: tuple[CapabilityFinding, ...]

class RoutePlan(CompilerModel):
    route: Literal["keyframe", "video", "animation_stage"]
    enabled: bool
    reason: str
    prompt_package: PromptPackage | None = None

class DirectorExecutionPlan(CompilerModel):
    plan: DirectorPlan
    routes: tuple[RoutePlan, ...]
    findings: tuple[CapabilityFinding, ...]
    requires_director_review: bool = False
    compilation_blocked: bool = False
