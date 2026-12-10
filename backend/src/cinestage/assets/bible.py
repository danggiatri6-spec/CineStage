"""Versioned Asset Bible for identity- and continuity-safe film production.

This is a domain contract, not a media storage implementation. Binary media is
stored by the asset repository; this module stores immutable version references
and the relationships needed by Director planning and generation.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AssetModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AssetKind(str, Enum):
    CHARACTER = "character"
    ENVIRONMENT = "environment"
    PROP = "prop"
    WARDROBE = "wardrobe"
    OTHER = "other"


class ReferenceRole(str, Enum):
    IDENTITY = "identity"
    FRONT = "front"
    PROFILE = "profile"
    BACK = "back"
    EXPRESSION = "expression"
    WARDROBE = "wardrobe"
    ENVIRONMENT = "environment"
    PROP = "prop"
    STYLE = "style"
    DETAIL = "detail"


class AssetLock(AssetModel):
    identity: bool = True
    appearance: bool = True
    proportions: bool = True
    palette: bool = True
    style: bool = True
    continuity: bool = True


class AssetReferenceImage(AssetModel):
    reference_id: str = Field(min_length=1)
    asset_version_id: str = Field(min_length=1)
    role: ReferenceRole
    view: str | None = None
    content_sha256: str | None = None
    approved: bool = False
    notes: str = ""

    @model_validator(mode="after")
    def approved_reference_must_be_content_addressed(self):
        if self.approved:
            import re
            if self.content_sha256 is None or re.fullmatch(r"[a-f0-9]{64}", self.content_sha256) is None:
                raise ValueError("approved reference images require a valid lowercase SHA-256")
        elif self.content_sha256 is not None:
            import re
            if re.fullmatch(r"[a-f0-9]{64}", self.content_sha256) is None:
                raise ValueError("reference image SHA-256 must be 64 lowercase hexadecimal characters")
        return self


class AssetVersion(AssetModel):
    version_id: str = Field(min_length=1)
    version_number: int = Field(ge=1)
    description: str = ""
    appearance: dict[str, Any] = Field(default_factory=dict)
    reference_images: tuple[AssetReferenceImage, ...] = ()
    source_version_id: str | None = None
    content_sha256: str | None = None
    created_at: str | None = None
    approved: bool = False
    locked: bool = False

    @model_validator(mode="after")
    def unique_reference_ids(self):
        ids = [ref.reference_id for ref in self.reference_images]
        if len(ids) != len(set(ids)):
            raise ValueError("reference_id values must be unique within an asset version")
        if any(ref.asset_version_id != self.version_id for ref in self.reference_images):
            raise ValueError("reference image must belong to its containing asset version")
        return self


class AssetRecord(AssetModel):
    asset_id: str = Field(min_length=1)
    entity_id: str = Field(min_length=1)
    kind: AssetKind
    canonical_name: str = Field(min_length=1)
    aliases: tuple[str, ...] = ()
    description: str = ""
    locks: AssetLock = Field(default_factory=AssetLock)
    versions: tuple[AssetVersion, ...] = ()
    active_version_id: str | None = None
    tags: tuple[str, ...] = ()
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_versions(self):
        version_ids = [version.version_id for version in self.versions]
        if len(version_ids) != len(set(version_ids)):
            raise ValueError("version_id values must be unique within an asset")
        numbers = [version.version_number for version in self.versions]
        if len(numbers) != len(set(numbers)):
            raise ValueError("version_number values must be unique within an asset")
        if self.active_version_id and self.active_version_id not in version_ids:
            raise ValueError("active_version_id must reference a version in this asset")
        return self

    @property
    def active_version(self) -> AssetVersion | None:
        return next(
            (version for version in self.versions if version.version_id == self.active_version_id),
            None,
        )


class AssetRelationshipKind(str, Enum):
    WEARS = "wears"
    CARRIES = "carries"
    LOCATED_IN = "located_in"
    BELONGS_TO = "belongs_to"
    VARIANT_OF = "variant_of"
    APPEARS_WITH = "appears_with"


class AssetRelationship(AssetModel):
    relationship_id: str = Field(min_length=1)
    source_entity_id: str = Field(min_length=1)
    target_entity_id: str = Field(min_length=1)
    kind: AssetRelationshipKind
    required: bool = False
    notes: str = ""


class AssetBible(AssetModel):
    schema_version: int = Field(default=1, ge=1)
    project_id: str = Field(min_length=1)
    bible_id: str = Field(min_length=1)
    revision: int = Field(default=1, ge=1)
    assets: tuple[AssetRecord, ...] = ()
    relationships: tuple[AssetRelationship, ...] = ()
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_graph(self):
        asset_ids = [asset.asset_id for asset in self.assets]
        entity_ids = [asset.entity_id for asset in self.assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("asset_id values must be unique")
        if len(entity_ids) != len(set(entity_ids)):
            raise ValueError("entity_id values must be unique")
        entities = set(entity_ids)

        relationship_ids: set[str] = set()
        for relationship in self.relationships:
            if relationship.relationship_id in relationship_ids:
                raise ValueError("relationship_id values must be unique")
            relationship_ids.add(relationship.relationship_id)
            if relationship.source_entity_id not in entities:
                raise ValueError("relationship source_entity_id is unknown")
            if relationship.target_entity_id not in entities:
                raise ValueError("relationship target_entity_id is unknown")
            if relationship.source_entity_id == relationship.target_entity_id:
                raise ValueError("asset relationship cannot target itself")

        return self

    def asset_for_entity(self, entity_id: str) -> AssetRecord | None:
        return next((asset for asset in self.assets if asset.entity_id == entity_id), None)

    def approved_active_assets(self) -> tuple[AssetRecord, ...]:
        """Return only assets whose active version is explicitly approved."""
        return tuple(
            asset for asset in self.assets
            if asset.active_version is not None and asset.active_version.approved
        )

    def require_generation_ready(self) -> None:
        """Fail closed if any active asset is missing or not approved/locked."""
        for asset in self.assets:
            if asset.active_version_id is None:
                raise ValueError(f"asset {asset.entity_id} has no active version")
            version = asset.active_version
            if version is None or not version.approved:
                raise ValueError(f"asset {asset.entity_id} active version is not approved")
            if asset.locks.continuity and not version.locked:
                raise ValueError(f"asset {asset.entity_id} continuity is locked but version is not locked")
