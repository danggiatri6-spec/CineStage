import pytest

from cinestage.execution.prompt_case_study import (
    ObservedShotResult, PromptAnalysis, PromptCaseStudy, PromptSource, ShotEffectSpec,
)


def source():
    return PromptSource(
        source_id="hell-grind-scene-73",
        source_type="open_film_project",
        source_url="https://higgsfield.ai/",
        creator="Higgsfield Studio",
        project_title="HELL GRIND",
        source_access="full_prompt_visible",
        retrieved_at="2026-12-10T00:00:00Z",
    )


def effect():
    return ShotEffectSpec(
        dramatic_intent="A character crawls toward an injured companion in a blizzard.",
        subject_and_count="Exactly two named characters.",
        staging_and_geometry="The crawling character remains screen left, five to eight metres from the companion.",
        action_and_timing=("0-2s: pauses and looks toward the companion", "2-5s: crawls forward through snow"),
        camera_and_optics="Low medium-wide camera, stable axis.",
        lighting_and_color="Cold overcast daylight, low saturation.",
        continuity_locks=("Injury state remains unchanged.", "Heavy fog and blizzard persist."),
        prohibited_outcomes=("No duplicate characters.", "No unscripted dialogue or music."),
    )


def test_source_prompt_and_gpt_inference_are_separate_fields():
    case = PromptCaseStudy(
        case_id="case-001", source=source(),
        raw_prompt="Original creator prompt, preserved verbatim.",
        intended_effect=effect(),
        observed_result=ObservedShotResult(
            observed_visual_facts=("Two figures visible in snowy field.",),
            review_status="partial_review",
        ),
        gpt_analysis=PromptAnalysis(
            breakdown=effect(),
            inferred_sections=("blocking", "timed_action", "continuity"),
            confidence_by_field={"staging_and_geometry": "high"},
            ambiguities=("Exact lens focal length not stated.",),
            analyst_model="GPT", analyst_version="6",
            analyzed_at="2026-12-10T00:00:00Z",
        ),
        extraction_status="analyzed",
    )
    assert case.raw_prompt.startswith("Original creator prompt")
    assert "Exact lens focal length not stated." in case.gpt_analysis.ambiguities
    assert case.raw_prompt != str(case.gpt_analysis)


def test_verified_requires_human_reviewed_result():
    with pytest.raises(ValueError, match="reviewed observed result"):
        PromptCaseStudy(
            case_id="case-002", source=source(), intended_effect=effect(),
            observed_result=ObservedShotResult(review_status="partial_review"),
            gpt_analysis=PromptAnalysis(
                breakdown=effect(), analyst_model="GPT", analyst_version="6",
                analyzed_at="2026-12-10T00:00:00Z",
            ),
            extraction_status="verified",
        )


def test_analysis_stage_requires_prompt_and_result_evidence():
    with pytest.raises(ValueError, match="observed_result"):
        PromptCaseStudy(
            case_id="case-003", source=source(), intended_effect=effect(),
            gpt_analysis=PromptAnalysis(
                breakdown=effect(), analyst_model="GPT", analyst_version="6",
                analyzed_at="2026-12-10T00:00:00Z",
            ),
            extraction_status="analyzed",
        )


def test_blank_original_prompt_is_not_accepted():
    with pytest.raises(ValueError, match="raw_prompt"):
        PromptCaseStudy(
            case_id="case-004", source=source(), raw_prompt="   ",
        )
