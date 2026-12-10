from cinestage.execution.creative_templates import (
    CreativeTemplate, CreativeTemplateRegistry, TemplateProvenance,
)
from cinestage.execution.shot_template_composer import (
    ShotTemplateCompositionRequest, compose_shot_templates,
)


def make_template(template_id, kind, fields, tags=("dramatic",), experimental=True):
    return CreativeTemplate(
        template_id=template_id, version=1, kind=kind, name=template_id,
        tags=tags, fields=fields, compatible_tasks=("image_to_video",),
        provenance=TemplateProvenance(source_name="unit-test", license_status="unknown"),
        experimental=experimental,
    )


def test_composer_selects_across_categories_and_returns_suggestions():
    registry = CreativeTemplateRegistry((
        make_template("shot-closeup", "shot", {"camera.framing": "CU"}),
        make_template("action-turn", "action", {"action.timing": "pause_then_turn"}),
        make_template("style-noir", "style", {"style.palette": "low_key_noir"}),
    ))
    result = compose_shot_templates(
        registry,
        ShotTemplateCompositionRequest(task="image_to_video", tags=("dramatic",)),
    )
    assert {item.kind for item in result.selected} == {"shot", "action", "style"}
    assert result.merged_suggestions["camera.framing"] == "CU"
    assert not result.requires_director_review


def test_composer_surfaces_conflicts_and_never_silently_picks_winner():
    registry = CreativeTemplateRegistry((
        make_template("shot-a", "shot", {"camera.move": "push_in"}),
        make_template("shot-b", "shot", {"camera.move": "track_left"}),
    ))
    result = compose_shot_templates(
        registry,
        ShotTemplateCompositionRequest(task="image_to_video", tags=("dramatic",), required_kinds=("shot",)),
    )
    assert "camera.move" not in result.merged_suggestions
    assert len(result.conflicts) == 1
    assert result.requires_director_review


def test_composer_does_not_suggest_over_creator_locked_fields():
    registry = CreativeTemplateRegistry((make_template("shot-a", "shot", {"camera.move": "push_in"}),))
    result = compose_shot_templates(
        registry,
        ShotTemplateCompositionRequest(
            task="image_to_video", tags=("dramatic",), required_kinds=("shot",),
            creator_locked_fields=("camera.move",),
        ),
    )
    assert result.merged_suggestions == {}
    assert result.locked_field_suggestions == ("camera.move",)
    assert result.requires_director_review
