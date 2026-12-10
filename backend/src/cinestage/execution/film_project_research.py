"""Import and index public AI-film project research without inventing evidence.

The importer accepts a caller-supplied repository snapshot. It does not crawl the
network, execute workflows, or claim that a project is open-source merely because
its repository is public.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ResearchModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


SourceKind = Literal["ai_film", "open_workflow", "example_project", "tutorial", "breakdown"]
AccessStatus = Literal["repository_public", "files_downloadable", "partial_access", "result_only", "unavailable"]
AssetKind = Literal[
    "prompt", "storyboard", "character_bible", "scene_bible", "workflow",
    "generation_settings", "generated_clip", "final_film", "source_code",
    "documentation", "style_bible", "other",
]
EvidenceOrigin = Literal[
    "creator_file", "creator_statement", "published_result",
    "visual_observation", "analyst_inference",
]
ExtractionStatus = Literal["discovered", "extracted", "structured", "reviewed", "tested"]


class FilmProjectAsset(ResearchModel):
    asset_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    kind: AssetKind
    origin: EvidenceOrigin
    extraction_status: ExtractionStatus = "discovered"
    source_url: str | None = None
    content_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    raw_text: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_raw_evidence(self):
        if self.raw_text is not None and not self.raw_text.strip():
            raise ValueError("raw_text must be omitted rather than stored blank")
        if self.origin == "creator_file" and self.extraction_status == "discovered" and self.raw_text:
            raise ValueError("creator file content cannot be marked discovered after extraction")
        return self


class FilmShotEvidence(ResearchModel):
    shot_id: str = Field(min_length=1)
    description: str | None = None
    prompt_asset_ids: tuple[str, ...] = ()
    storyboard_asset_ids: tuple[str, ...] = ()
    reference_asset_ids: tuple[str, ...] = ()
    output_asset_ids: tuple[str, ...] = ()
    creator_intent_asset_ids: tuple[str, ...] = ()
    analysis_asset_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_unique_links(self):
        for name in (
            "prompt_asset_ids", "storyboard_asset_ids", "reference_asset_ids",
            "output_asset_ids", "creator_intent_asset_ids", "analysis_asset_ids",
        ):
            values = getattr(self, name)
            if len(values) != len(set(values)):
                raise ValueError(f"{name} must contain unique asset IDs")
        return self


class FilmProjectResearch(ResearchModel):
    project_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source_kind: SourceKind
    repository_url: str | None = None
    project_url: str | None = None
    creator: str | None = None
    source_revision: str | None = None
    access_status: AccessStatus
    license_name: str | None = None
    license_status: Literal["known", "unknown", "not_applicable"] = "unknown"
    assets: tuple[FilmProjectAsset, ...] = ()
    shots: tuple[FilmShotEvidence, ...] = ()
    research_notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_project_links(self):
        asset_ids = [asset.asset_id for asset in self.assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("project asset IDs must be unique")
        known = set(asset_ids)
        for shot in self.shots:
            links = (
                shot.prompt_asset_ids + shot.storyboard_asset_ids + shot.reference_asset_ids
                + shot.output_asset_ids + shot.creator_intent_asset_ids + shot.analysis_asset_ids
            )
            missing = sorted(set(links) - known)
            if missing:
                raise ValueError(f"shot {shot.shot_id} references unknown assets: {', '.join(missing)}")
        if self.license_status == "known" and not self.license_name:
            raise ValueError("known license status requires license_name")
        if self.access_status == "unavailable" and self.assets:
            raise ValueError("unavailable projects cannot claim extracted assets")
        return self


class FilmProjectResearchError(ValueError):
    """Malformed research manifest or unsupported source record."""


def load_film_project_manifest(raw_json: str) -> FilmProjectResearch:
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise FilmProjectResearchError(f"invalid project manifest JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise FilmProjectResearchError("project manifest root must be an object")
    try:
        return FilmProjectResearch.model_validate(payload)
    except Exception as exc:
        raise FilmProjectResearchError(str(exc)) from exc


def export_film_project_manifest(project: FilmProjectResearch) -> str:
    """Stable, human-reviewable JSON serialization; source fields remain untouched."""
    return json.dumps(project.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
