"""Reusable character, scene, action and shot templates.

Templates store structured creative intent and references. They are not tied to
one image/video provider; prompt recipes compile them for a selected model.
"""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

TemplateKind = Literal["character", "scene", "action", "shot", "style", "continuity"]
LicenseStatus = Literal["original", "open_license", "licensed", "reference_only", "unknown"]


class TemplateProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source_name: str = Field(min_length=1)
    source_url: str | None = None
    author: str | None = None
    license_name: str | None = None
    license_status: LicenseStatus = "unknown"
    attribution: str | None = None
    commercial_use_allowed: bool = False
    redistribution_allowed: bool = False
    notes: str | None = None

    @model_validator(mode="after")
    def require_license_for_permissions(self):
        if (self.commercial_use_allowed or self.redistribution_allowed) and not self.license_name:
            raise ValueError("usage permissions require an explicit license_name")
        if self.license_status == "open_license" and not self.license_name:
            raise ValueError("open-license templates must identify the license")
        return self


class CreativeTemplate(BaseModel):
    """Portable template; provider-specific prompt text belongs in PromptRecipe."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    template_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    kind: TemplateKind
    name: str = Field(min_length=1)
    description: str = ""
    tags: tuple[str, ...] = ()
    fields: dict[str, str | int | float | bool | list[str]] = Field(default_factory=dict)
    required_fields: tuple[str, ...] = ()
    reference_asset_roles: tuple[str, ...] = ()
    compatible_tasks: tuple[str, ...] = ()
    provenance: TemplateProvenance
    experimental: bool = True

    @model_validator(mode="after")
    def validate_template(self):
        if len(self.tags) != len(set(self.tags)):
            raise ValueError("template tags must be unique")
        if len(self.required_fields) != len(set(self.required_fields)):
            raise ValueError("required_fields must be unique")
        missing = [key for key in self.required_fields if key not in self.fields]
        if missing:
            raise ValueError(f"required template fields missing: {', '.join(missing)}")
        return self


class TemplateSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: TemplateKind
    task: str
    tags: tuple[str, ...] = ()
    required_reference_roles: tuple[str, ...] = ()


class CreativeTemplateRegistry:
    """Simple deterministic catalogue; ranking/routing can be layered above."""
    def __init__(self, templates: tuple[CreativeTemplate, ...] = ()):
        self._templates: dict[str, CreativeTemplate] = {}
        for template in templates:
            self.register(template)

    def register(self, template: CreativeTemplate) -> None:
        if template.template_id in self._templates:
            raise ValueError(f"creative template already registered: {template.template_id}")
        self._templates[template.template_id] = template

    def select(self, request: TemplateSelection) -> tuple[CreativeTemplate, ...]:
        wanted_tags = set(request.tags)
        wanted_roles = set(request.required_reference_roles)
        matches = [
            item for item in self._templates.values()
            if item.kind == request.kind
            and request.task in item.compatible_tasks
            and wanted_tags.issubset(set(item.tags))
            and wanted_roles.issubset(set(item.reference_asset_roles))
        ]
        return tuple(sorted(matches, key=lambda item: (not item.experimental, item.name.lower(), item.template_id)))
