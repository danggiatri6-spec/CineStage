"""Evidence-separated prompt case studies for reverse-engineering real AI shots.

Raw source prompts, intended shot outcomes, observed outputs, and GPT analysis
are stored independently. GPT analysis is never promoted to source fact.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PromptSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source_id: str = Field(min_length=1)
    source_type: Literal["open_film_project", "creator_breakdown", "official_tutorial", "community_shot"]
    source_url: str = Field(min_length=8)
    creator: str | None = None
    project_title: str | None = None
    source_access: Literal["full_prompt_visible", "partial_prompt_visible", "method_only", "result_only"]
    retrieved_at: str
    source_notes: str | None = None


class ShotEffectSpec(BaseModel):
    """What the creator intended the generated shot to achieve."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    dramatic_intent: str | None = None
    subject_and_count: str | None = None
    starting_state: str | None = None
    staging_and_geometry: str | None = None
    action_and_timing: tuple[str, ...] = ()
    performance_and_emotion: str | None = None
    camera_and_optics: str | None = None
    lighting_and_color: str | None = None
    environment_and_physics: str | None = None
    dialogue_and_audio: str | None = None
    continuity_locks: tuple[str, ...] = ()
    prohibited_outcomes: tuple[str, ...] = ()
    ending_state: str | None = None


class ObservedShotResult(BaseModel):
    """What can actually be seen/heard in the delivered result."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    result_url: str | None = None
    asset_id: str | None = None
    observed_visual_facts: tuple[str, ...] = ()
    observed_audio_facts: tuple[str, ...] = ()
    observed_failures: tuple[str, ...] = ()
    reviewer_notes: str | None = None
    review_status: Literal["not_reviewed", "partial_review", "reviewed"] = "not_reviewed"


class PromptAnalysis(BaseModel):
    """GPT's interpretation, explicitly labeled as analysis rather than source."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    breakdown: ShotEffectSpec
    inferred_sections: tuple[str, ...] = ()
    confidence_by_field: dict[str, Literal["high", "medium", "low"]] = Field(default_factory=dict)
    ambiguities: tuple[str, ...] = ()
    inferred_model_behavior: tuple[str, ...] = ()
    reusable_patterns: tuple[str, ...] = ()
    failure_diagnosis: tuple[str, ...] = ()
    analyst_model: str = Field(min_length=1)
    analyst_version: str = Field(min_length=1)
    analyzed_at: str


class PromptCaseStudy(BaseModel):
    """One immutable source prompt/result pairing with optional GPT analysis."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    case_id: str = Field(min_length=1)
    source: PromptSource
    raw_prompt: str | None = None
    prompt_language: str | None = None
    provider_id: str | None = None
    model_id: str | None = None
    generation_settings: dict[str, str | int | float | bool] = Field(default_factory=dict)
    source_generation_id: str | None = None
    source_asset_ids: tuple[str, ...] = ()
    intended_effect: ShotEffectSpec | None = None
    observed_result: ObservedShotResult | None = None
    gpt_analysis: PromptAnalysis | None = None
    extraction_status: Literal["source_captured", "effect_captured", "result_captured", "analyzed", "verified"] = "source_captured"

    @model_validator(mode="after")
    def validate_evidence_stages(self):
        if self.extraction_status in {"effect_captured", "result_captured", "analyzed", "verified"}:
            if self.intended_effect is None:
                raise ValueError("this extraction status requires intended_effect")
        if self.extraction_status in {"result_captured", "analyzed", "verified"}:
            if self.observed_result is None:
                raise ValueError("this extraction status requires observed_result")
        if self.extraction_status in {"analyzed", "verified"} and self.gpt_analysis is None:
            raise ValueError("this extraction status requires gpt_analysis")
        if self.extraction_status == "verified":
            if self.observed_result is None or self.observed_result.review_status != "reviewed":
                raise ValueError("verified case studies require a reviewed observed result")
        if self.raw_prompt is not None and not self.raw_prompt.strip():
            raise ValueError("raw_prompt must be omitted rather than stored blank")
        return self
