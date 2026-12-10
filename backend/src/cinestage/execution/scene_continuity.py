"""Versioned scene identity, reference approval, and shot binding contracts.

This is the P0 domain layer. It deliberately does not infer identity from names,
upload media, or call a generation provider. Callers must resolve a screenplay
scene to a stable scene_id and supply content-addressed asset metadata.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SceneModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SceneReferenceAsset(SceneModel):
    asset_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    scene_version_id: str = Field(min_length=1)
    role: Literal[
        "master_establishing", "view_angle", "floor_plan", "layout",
        "detail", "lighting_state", "weather_state", "temporal_state",
        "continuity_plate",
    ]
    uri: str = Field(min_length=1)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    origin: Literal["creator_upload", "generated_candidate", "imported_project", "extracted_frame"]
    approval: Literal["pending", "approved", "rejected"] = "pending"
    viewpoint: str | None = None
    locked_facts: tuple[str, ...] = ()
    uncertain_details: tuple[str, ...] = ()
    derived_from_asset_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_asset_metadata(self):
        if any(not value.strip() for value in self.locked_facts + self.uncertain_details):
            raise ValueError("scene reference facts must not be blank")
        if len(set(self.derived_from_asset_ids)) != len(self.derived_from_asset_ids):
            raise ValueError("derived_from_asset_ids must be unique")
        if self.asset_id in self.derived_from_asset_ids:
            raise ValueError("a scene reference cannot derive from itself")
        return self


class SceneVersion(SceneModel):
    scene_version_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    version_number: int = Field(ge=1)
    state_id: str | None = None
    master_reference_asset_id: str | None = None
    identity_anchors: tuple[str, ...] = ()
    fixed_elements: tuple[str, ...] = ()
    variable_elements: tuple[str, ...] = ()
    change_reason: str | None = None
    state: dict[str, str] = Field(default_factory=dict)
    approval: Literal["draft", "approved", "archived"] = "draft"

    @model_validator(mode="after")
    def validate_version_content(self):
        for field_name in ("identity_anchors", "fixed_elements", "variable_elements"):
            if any(not value.strip() for value in getattr(self, field_name)):
                raise ValueError(f"{field_name} must not contain blank values")
        if self.change_reason is not None and not self.change_reason.strip():
            raise ValueError("change_reason must not be blank")
        if self.state_id is not None and not self.state_id.strip():
            raise ValueError("state_id must not be blank")
        if any(not key.strip() or not value.strip() for key, value in self.state.items()):
            raise ValueError("scene state keys and values must not be blank")
        return self


class SceneEntity(SceneModel):
    scene_id: str = Field(min_length=1)
    canonical_name: str = Field(min_length=1)
    aliases: tuple[str, ...] = ()
    reference_status: Literal[
        "reference_required", "draft", "approved", "needs_review", "archived"
    ] = "reference_required"
    active_version_id: str | None = None

    @model_validator(mode="after")
    def validate_scene_identity(self):
        if not self.canonical_name.strip():
            raise ValueError("canonical_name must not be blank")
        if any(not alias.strip() for alias in self.aliases):
            raise ValueError("scene aliases must not be blank")
        if self.active_version_id is not None and not self.active_version_id.strip():
            raise ValueError("active_version_id must not be blank")
        if self.reference_status == "approved" and self.active_version_id is None:
            raise ValueError("an approved scene must identify its active version")
        return self


class ScenePackage(SceneModel):
    scene: SceneEntity
    versions: tuple[SceneVersion, ...] = ()
    reference_assets: tuple[SceneReferenceAsset, ...] = ()

    @model_validator(mode="after")
    def validate_package_integrity(self):
        version_ids = [item.scene_version_id for item in self.versions]
        version_numbers = [item.version_number for item in self.versions]
        state_ids = [item.state_id for item in self.versions if item.state_id is not None]
        asset_ids = [item.asset_id for item in self.reference_assets]
        if len(version_ids) != len(set(version_ids)):
            raise ValueError("scene version IDs must be unique")
        if len(version_numbers) != len(set(version_numbers)):
            raise ValueError("scene version numbers must be unique")
        if len(state_ids) != len(set(state_ids)):
            raise ValueError("scene state IDs must be unique")
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("scene reference asset IDs must be unique")
        versions = {item.scene_version_id: item for item in self.versions}
        for version in self.versions:
            if version.scene_id != self.scene.scene_id:
                raise ValueError("scene version belongs to a different scene")
        for asset in self.reference_assets:
            version = versions.get(asset.scene_version_id)
            if asset.scene_id != self.scene.scene_id or version is None:
                raise ValueError("scene reference must bind to a version in this scene")
        if self.scene.active_version_id is not None:
            active = versions.get(self.scene.active_version_id)
            if active is None:
                raise ValueError("active scene version does not exist in package")
            if active.approval != "approved":
                raise ValueError("active scene version must be approved")
        return self


class ShotSceneBinding(SceneModel):
    shot_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    scene_version_id: str = Field(min_length=1)
    scene_state_id: str | None = None
    selected_reference_asset_ids: tuple[str, ...] = ()
    required_viewpoint: str | None = None
    reference_selection_reason: str | None = None
    continuity_constraints: tuple[str, ...] = ()
    binding_origin: Literal["creator", "screenplay", "model_inference", "continuity_rule"]
    binding_revision: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_binding(self):
        if len(set(self.selected_reference_asset_ids)) != len(self.selected_reference_asset_ids):
            raise ValueError("selected scene reference IDs must be unique")
        if any(not value.strip() for value in self.continuity_constraints):
            raise ValueError("continuity constraints must not be blank")
        if self.reference_selection_reason is not None and not self.reference_selection_reason.strip():
            raise ValueError("reference selection reason must not be blank")
        return self


class ScenePreflightResult(SceneModel):
    ready: bool
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    resolved_scene_id: str
    resolved_scene_version_id: str | None = None
    selected_reference_asset_ids: tuple[str, ...] = ()


def preflight_scene_binding(
    package: ScenePackage,
    binding: ShotSceneBinding,
) -> ScenePreflightResult:
    """Check that a shot is bound to approved, same-scene, content-addressed refs."""
    blockers: list[str] = []
    warnings: list[str] = []
    scene = package.scene

    if binding.scene_id != scene.scene_id:
        blockers.append("shot scene_id does not match the supplied scene package")
    if scene.reference_status != "approved":
        blockers.append(f"scene reference status is {scene.reference_status}, not approved")

    versions = {item.scene_version_id: item for item in package.versions}
    version = versions.get(binding.scene_version_id)
    if version is None:
        blockers.append("bound scene version does not exist")
    else:
        if version.scene_id != binding.scene_id:
            blockers.append("bound scene version belongs to a different scene")
        if version.approval != "approved":
            blockers.append("bound scene version is not approved")
        if binding.scene_state_id is not None and binding.scene_state_id != version.state_id:
            blockers.append("bound scene state does not match the selected scene version state")
        if scene.active_version_id != binding.scene_version_id:
            warnings.append("shot is bound to a non-active scene version; historical take replay is allowed")

    assets = {item.asset_id: item for item in package.reference_assets}
    selected: list[SceneReferenceAsset] = []
    for asset_id in binding.selected_reference_asset_ids:
        asset = assets.get(asset_id)
        if asset is None:
            blockers.append(f"selected scene reference asset does not exist: {asset_id}")
            continue
        if asset.scene_id != binding.scene_id:
            blockers.append(f"selected reference belongs to another scene: {asset_id}")
        if asset.scene_version_id != binding.scene_version_id:
            blockers.append(f"selected reference belongs to another scene version: {asset_id}")
        if asset.approval != "approved":
            blockers.append(f"selected scene reference is not approved: {asset_id}")
        selected.append(asset)

    master_id = version.master_reference_asset_id if version else None
    master = assets.get(master_id) if master_id else None
    if master is None:
        blockers.append("bound scene version has no master reference image")
    elif master.approval != "approved":
        blockers.append("master scene reference image is not approved")
    elif master.scene_id != binding.scene_id or master.scene_version_id != binding.scene_version_id:
        blockers.append("master scene reference image is bound to a different scene/version")

    if master is not None and master.approval == "approved" and master.asset_id not in binding.selected_reference_asset_ids:
        warnings.append("master reference is approved but not explicitly selected for this shot")
    if not binding.selected_reference_asset_ids:
        warnings.append("no viewpoint-specific reference selected; master reference is the only spatial anchor")
    if binding.required_viewpoint is not None:
        if not any(
            asset.approval == "approved" and asset.viewpoint == binding.required_viewpoint
            for asset in selected
        ):
            blockers.append("required scene viewpoint is not present in the selected approved references")

    return ScenePreflightResult(
        ready=not blockers,
        blockers=tuple(dict.fromkeys(blockers)),
        warnings=tuple(dict.fromkeys(warnings)),
        resolved_scene_id=scene.scene_id,
        resolved_scene_version_id=binding.scene_version_id if version else None,
        selected_reference_asset_ids=binding.selected_reference_asset_ids,
    )
