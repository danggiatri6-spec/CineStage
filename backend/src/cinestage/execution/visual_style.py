"""Project-wide visual style bible and deterministic template compatibility.

The bible is the project's visual source of truth. Template profiles describe
what an imported or curated asset/workflow tends to produce. Compatibility
assessment is advisory and deterministic; it does not claim to judge pixels.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

StyleDimension = Literal[
    "visual_medium", "realism_level", "palette_family", "lighting_language",
    "material_language", "linework", "camera_language", "rendering_language",
]
MismatchSeverity = Literal["none", "soft", "hard"]


class VisualStyleBible(BaseModel):
    """Versioned project-level visual identity and non-negotiable constraints."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    bible_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    name: str = Field(min_length=1)
    visual_medium: str = Field(min_length=1)
    realism_level: str = Field(min_length=1)
    palette_family: str = Field(min_length=1)
    lighting_language: str = Field(min_length=1)
    material_language: str = Field(min_length=1)
    linework: str = Field(min_length=1)
    camera_language: str = Field(min_length=1)
    rendering_language: str = Field(min_length=1)
    palette_hex: tuple[str, ...] = ()
    style_reference_asset_ids: tuple[str, ...] = ()
    hard_lock_dimensions: frozenset[StyleDimension] = frozenset({
        "visual_medium", "realism_level", "rendering_language",
    })
    soft_lock_dimensions: frozenset[StyleDimension] = frozenset({
        "palette_family", "lighting_language", "material_language",
        "linework", "camera_language",
    })
    global_positive_rules: tuple[str, ...] = ()
    global_negative_rules: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_style_locks(self):
        if self.hard_lock_dimensions & self.soft_lock_dimensions:
            raise ValueError("a style dimension cannot be both hard-locked and soft-locked")
        import re
        if any(re.fullmatch(r"#[0-9A-Fa-f]{6}", color) is None for color in self.palette_hex):
            raise ValueError("palette_hex entries must be six-digit hex colors")
        if len(self.palette_hex) != len(set(color.lower() for color in self.palette_hex)):
            raise ValueError("palette_hex entries must be unique")
        if len(self.style_reference_asset_ids) != len(set(self.style_reference_asset_ids)):
            raise ValueError("style reference asset IDs must be unique")
        return self

    def style_directive(self) -> str:
        """Stable text block to be injected into shot prompts by the Director."""
        dimensions = (
            ("Visual medium", self.visual_medium),
            ("Realism", self.realism_level),
            ("Palette", self.palette_family),
            ("Lighting", self.lighting_language),
            ("Materials", self.material_language),
            ("Linework", self.linework),
            ("Camera language", self.camera_language),
            ("Rendering", self.rendering_language),
        )
        lines = [f"{label}: {value}." for label, value in dimensions]
        if self.palette_hex:
            lines.append("Color anchors: " + ", ".join(self.palette_hex) + ".")
        lines.extend(f"Maintain: {rule}" for rule in self.global_positive_rules)
        lines.extend(f"Avoid: {rule}" for rule in self.global_negative_rules)
        return "\n".join(lines)


class TemplateStyleProfile(BaseModel):
    """Declared style characteristics for a character, scene, shot, or workflow."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    profile_id: str = Field(min_length=1)
    visual_medium: str | None = None
    realism_level: str | None = None
    palette_family: str | None = None
    lighting_language: str | None = None
    material_language: str | None = None
    linework: str | None = None
    camera_language: str | None = None
    rendering_language: str | None = None
    compatible_bible_ids: tuple[str, ...] = ()
    intentionally_contrasting_dimensions: frozenset[StyleDimension] = frozenset()


class StyleDimensionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dimension: StyleDimension
    expected: str
    actual: str | None = None
    severity: MismatchSeverity
    reason: str


class StyleCompatibilityReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    bible_id: str
    bible_version: int
    profile_id: str
    compatible: bool
    score: float = Field(ge=0, le=100)
    hard_mismatches: tuple[StyleDimensionResult, ...] = ()
    soft_mismatches: tuple[StyleDimensionResult, ...] = ()
    unspecified_dimensions: tuple[StyleDimension, ...] = ()


class StyleCompatibilityEngine:
    """Compare declared style metadata; missing metadata is unknown, not a match."""
    DIMENSIONS: tuple[StyleDimension, ...] = (
        "visual_medium", "realism_level", "palette_family", "lighting_language",
        "material_language", "linework", "camera_language", "rendering_language",
    )

    def assess(
        self, bible: VisualStyleBible, profile: TemplateStyleProfile,
    ) -> StyleCompatibilityReport:
        if profile.compatible_bible_ids and bible.bible_id not in profile.compatible_bible_ids:
            mismatch = StyleDimensionResult(
                dimension="visual_medium", expected=bible.bible_id,
                actual=", ".join(profile.compatible_bible_ids),
                severity="hard",
                reason="template explicitly excludes this project style bible",
            )
            return StyleCompatibilityReport(
                bible_id=bible.bible_id, bible_version=bible.version,
                profile_id=profile.profile_id, compatible=False, score=0,
                hard_mismatches=(mismatch,),
            )

        hard: list[StyleDimensionResult] = []
        soft: list[StyleDimensionResult] = []
        unknown: list[StyleDimension] = []
        total_weight = 0
        penalty = 0
        for dimension in self.DIMENSIONS:
            expected = getattr(bible, dimension)
            actual = getattr(profile, dimension)
            if actual is None:
                unknown.append(dimension)
                continue
            if actual.strip().casefold() == expected.strip().casefold():
                continue
            if dimension in profile.intentionally_contrasting_dimensions:
                # Explicit creative contrast is permitted only for soft dimensions.
                if dimension in bible.hard_lock_dimensions:
                    hard.append(StyleDimensionResult(
                        dimension=dimension, expected=expected, actual=actual,
                        severity="hard",
                        reason="intentional contrast cannot override a hard project lock",
                    ))
                    total_weight += 4
                    penalty += 4
                continue
            if dimension in bible.hard_lock_dimensions:
                hard.append(StyleDimensionResult(
                    dimension=dimension, expected=expected, actual=actual,
                    severity="hard", reason="conflicts with a project hard lock",
                ))
                total_weight += 4
                penalty += 4
            elif dimension in bible.soft_lock_dimensions:
                soft.append(StyleDimensionResult(
                    dimension=dimension, expected=expected, actual=actual,
                    severity="soft", reason="differs from the project visual identity",
                ))
                total_weight += 1
                penalty += 1

        # Missing declarations reduce confidence, not the compatibility score.
        # A fully unspecified profile therefore cannot be presented as verified.
        total_weight += len(unknown)
        score = 100.0 if total_weight == 0 else max(0.0, 100.0 * (total_weight - penalty) / total_weight)
        return StyleCompatibilityReport(
            bible_id=bible.bible_id, bible_version=bible.version,
            profile_id=profile.profile_id, compatible=not hard, score=round(score, 2),
            hard_mismatches=tuple(hard), soft_mismatches=tuple(soft),
            unspecified_dimensions=tuple(unknown),
        )
