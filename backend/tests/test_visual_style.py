import pytest
from pydantic import ValidationError

from cinestage.execution.visual_style import (
    StyleCompatibilityEngine, TemplateStyleProfile, VisualStyleBible,
)


def bible(**overrides):
    values = dict(
        bible_id="series-main", version=3, name="Cinematic 2.5D",
        visual_medium="2.5D cinematic animation",
        realism_level="stylized semi-realistic",
        palette_family="muted teal and warm amber",
        lighting_language="soft motivated cinematic lighting",
        material_language="physically based matte materials",
        linework="subtle clean contours",
        camera_language="cinematic restrained camera",
        rendering_language="unified high quality 2.5D render",
        palette_hex=("#24566A", "#D99A52"),
    )
    values.update(overrides)
    return VisualStyleBible(**values)


def test_matching_template_profile_is_fully_compatible():
    project = bible()
    profile = TemplateStyleProfile(
        profile_id="character-main",
        visual_medium=project.visual_medium,
        realism_level=project.realism_level,
        palette_family=project.palette_family,
        lighting_language=project.lighting_language,
        material_language=project.material_language,
        linework=project.linework,
        camera_language=project.camera_language,
        rendering_language=project.rendering_language,
    )
    report = StyleCompatibilityEngine().assess(project, profile)
    assert report.compatible is True
    assert report.score == 100
    assert report.hard_mismatches == ()
    assert report.soft_mismatches == ()


def test_hard_mismatch_blocks_automatic_selection():
    report = StyleCompatibilityEngine().assess(
        bible(),
        TemplateStyleProfile(
            profile_id="photoreal-workflow",
            visual_medium="photoreal live action",
        ),
    )
    assert report.compatible is False
    assert report.hard_mismatches[0].dimension == "visual_medium"


def test_soft_mismatch_warns_but_does_not_block():
    report = StyleCompatibilityEngine().assess(
        bible(),
        TemplateStyleProfile(
            profile_id="warm-lit-scene",
            lighting_language="hard neon lighting",
        ),
    )
    assert report.compatible is True
    assert len(report.soft_mismatches) == 1
    assert report.score < 100


def test_intentional_contrast_is_allowed_only_for_soft_dimensions():
    report = StyleCompatibilityEngine().assess(
        bible(),
        TemplateStyleProfile(
            profile_id="flashback-scene",
            palette_family="desaturated monochrome",
            intentionally_contrasting_dimensions=frozenset({"palette_family"}),
        ),
    )
    assert report.compatible is True
    assert report.soft_mismatches == ()


def test_intentional_contrast_cannot_override_hard_lock():
    report = StyleCompatibilityEngine().assess(
        bible(),
        TemplateStyleProfile(
            profile_id="photoreal-flashback",
            visual_medium="photoreal live action",
            intentionally_contrasting_dimensions=frozenset({"visual_medium"}),
        ),
    )
    assert report.compatible is False


def test_unknown_style_metadata_is_reported_not_assumed_compatible():
    report = StyleCompatibilityEngine().assess(
        bible(), TemplateStyleProfile(profile_id="unprofiled-template"),
    )
    assert report.compatible is True
    assert len(report.unspecified_dimensions) == 8
    assert report.score == 100


def test_explicit_bible_exclusion_is_hard_incompatible():
    report = StyleCompatibilityEngine().assess(
        bible(),
        TemplateStyleProfile(
            profile_id="other-series-style", compatible_bible_ids=("another-series",),
        ),
    )
    assert report.compatible is False


def test_style_bible_rejects_invalid_palette_and_overlapping_locks():
    with pytest.raises(ValidationError, match="six-digit hex"):
        bible(palette_hex=("not-a-color",))
    with pytest.raises(ValidationError, match="both hard-locked"):
        bible(soft_lock_dimensions=frozenset({"visual_medium"}))


def test_style_directive_is_deterministic_and_contains_project_rules():
    project = bible(global_positive_rules=("Keep character proportions stable.",))
    directive = project.style_directive()
    assert "Visual medium: 2.5D cinematic animation." in directive
    assert "Keep character proportions stable." in directive
    assert "#24566A" in directive
