from __future__ import annotations

import json
from pathlib import Path

import pytest

from cinestage.execution.structured_prompt_compiler import CameraPlan, SoundPlan, StructuredShotIntent
from cinestage.execution.template_hub import (
    TemplateHubError,
    apply_shot_preset,
    load_jsonl_records,
    load_shot_preset_catalog,
    search_templates,
    TemplateRepository,
    validate_template_records,
)


ROOT = Path(__file__).resolve().parents[2]


def sample_intent(camera=None, **camera_updates):
    camera = camera or CameraPlan(**camera_updates)
    return StructuredShotIntent(
        task="image_to_video",
        input_mode="image",
        duration_seconds=3,
        source_shot_id="shot-01",
        source_reference_ids=("keyframe-01",),
        camera=camera,
    )


def test_seed_jsonl_records_validate_against_canonical_schema():
    schema = json.loads((ROOT / "schemas/cinematic-template.schema.json").read_text())
    records = load_jsonl_records((ROOT / "data/template-catalog.seed.jsonl").read_text())
    validated = validate_template_records(records, schema)
    assert len(validated) == 20


def test_shot_preset_catalog_contains_ten_extracted_presets():
    catalog = json.loads((ROOT / "templates/film-shot-presets.v1.json").read_text())
    presets = load_shot_preset_catalog(json.dumps(catalog))
    assert len(presets) == 10
    assert len({item["template_id"] for item in presets}) == 10


def test_search_filters_shot_presets_by_category_and_tags():
    catalog = json.loads((ROOT / "templates/film-shot-presets.v1.json").read_text())
    presets = load_shot_preset_catalog(json.dumps(catalog))
    matches = search_templates(presets, category="film.shot", query="tracking")
    assert [item["title"] for item in matches] == ["Tracking Follow"]


def test_apply_preset_fills_missing_camera_fields():
    catalog = json.loads((ROOT / "templates/film-shot-presets.v1.json").read_text())
    preset = load_shot_preset_catalog(json.dumps(catalog))[0]
    result = apply_shot_preset(sample_intent(), preset)
    assert result.camera.framing == "CU"
    assert result.camera.focal_length_mm == 85
    assert result.camera.aperture_f_stop == 1.8
    assert result.camera.movement == "slow push in"
    assert result.interpretation_notes


def test_apply_preset_never_overwrites_creator_camera_direction():
    catalog = json.loads((ROOT / "templates/film-shot-presets.v1.json").read_text())
    preset = load_shot_preset_catalog(json.dumps(catalog))[0]
    result = apply_shot_preset(
        sample_intent(camera=CameraPlan(framing="ECU", movement="creator dolly right", focal_length_mm=35)),
        preset,
    )
    assert result.camera.framing == "ECU"
    assert result.camera.movement == "creator dolly right"
    assert result.camera.focal_length_mm == 35
    assert result.camera.aperture_f_stop == 1.8


def test_catalog_rejects_duplicate_ids():
    catalog = {"records": [
        {"template_id": "same", "normalized_parameters": {}, "source_camera_block": ""},
        {"template_id": "same", "normalized_parameters": {}, "source_camera_block": ""},
    ]}
    with pytest.raises(TemplateHubError, match="duplicate"):
        load_shot_preset_catalog(json.dumps(catalog))


def test_method_templates_keep_source_evidence_separate_from_analysis():
    schema = json.loads((ROOT / "schemas/cinematic-template.schema.json").read_text())
    records = load_jsonl_records((ROOT / "data/template-catalog.seed.jsonl").read_text())
    validated = validate_template_records(records, schema)
    by_id = {item["template_id"]: item for item in validated}
    item = by_id["film.performance.physical_micro_action"]
    assert item["provenance"]["access_status"] == "raw_file_accessible"
    assert item["evidence"]["source_original"]["prompt_text"] is None
    assert item["evidence"]["creator_intent"]["statement"]
    assert item["evidence"]["model_analysis"]["summary"]
    assert item["validation"]["execution_test"] == "not_run"


def test_search_finds_visual_contract_and_video_task_card_methods():
    records = load_jsonl_records((ROOT / "data/template-catalog.seed.jsonl").read_text())
    visual = search_templates(records, category="film.preproduction", query="visual contract")
    task_cards = search_templates(records, category="ai.workflow", tags=("task-card",))
    assert {item["template_id"] for item in visual} == {
        "film.preproduction.visual_contract",
        "film.visual_contract.immutable_mutable_layers",
    }
    assert [item["template_id"] for item in task_cards] == ["film.workflow.video_task_card"]


def test_storyboard_asset_and_review_templates_are_discoverable():
    records = load_jsonl_records((ROOT / "data/template-catalog.seed.jsonl").read_text())
    storyboard = search_templates(records, category="film.preproduction", query="director storyboard")
    asset = search_templates(records, category="film.preproduction", query="static visual asset")
    review = search_templates(records, category="film.shot", query="generated clip review")
    beat = search_templates(records, category="film.shot", query="one-beat prompt")
    assert storyboard[0]["template_id"] == "film.preproduction.director_storyboard"
    assert asset[0]["template_id"] == "film.asset.static_asset_brief"
    assert review[0]["template_id"] == "film.review.execution_review"
    assert beat[0]["template_id"] == "film.shot.beat_prompt_structure"


def test_template_repository_loads_all_catalog_layers():
    repository = TemplateRepository.from_directory(ROOT)
    assert repository.summary() == {
        "structured_templates": 20,
        "shot_presets": 10,
        "imported_workflows": 5,
        "workflow_execution_tested": 0,
    }
    assert repository.get_template("film.performance.physical_micro_action") is not None
    assert repository.get_shot_preset("film.shot.preset.intimate_close_up") is not None
    assert repository.get_workflow("comfyui.kling4.i2v")["status"] == "imported_not_executed"


def test_template_repository_search_is_category_and_tag_aware():
    repository = TemplateRepository.from_directory(ROOT)
    found = repository.search(category="film.shot", tags=("continuity",), query="last-frame")
    assert [item["template_id"] for item in found] == ["film.continuity.last_frame_chaining"]


def test_repository_search_all_returns_typed_results_across_catalog_layers():
    repository = TemplateRepository.from_directory(ROOT)
    results = repository.search_all(query="close")
    kinds = {item["record_type"] for item in results}
    assert "shot_preset" in kinds
    assert all("record_type" in item for item in results)
    workflows = repository.search_workflows(task="image_to_video")
    assert len(workflows) >= 2


def test_character_scene_and_state_ledger_templates_are_discoverable():
    repository = TemplateRepository.from_directory(ROOT)
    character = repository.search(category="film.preproduction", tags=("identity-lock",))
    scene = repository.search(category="film.preproduction", tags=("scene", "lighting-lock"))
    ledger = repository.search(category="film.shot", tags=("state-ledger",))
    assert character[0]["template_id"] == "film.character.identity_turnaround_sheet"
    assert scene[0]["template_id"] == "film.scene.visual_bible_lock"
    assert ledger[0]["template_id"] == "film.continuity.generation_state_ledger"
    assert "not a cross-model consistency guarantee" in ledger[0]["evidence"]["model_analysis"]["summary"]


def test_character_and_scene_templates_preserve_creator_approved_asset_roles():
    repository = TemplateRepository.from_directory(ROOT)
    character = repository.get_template("film.character.identity_turnaround_sheet")
    scene = repository.get_template("film.scene.visual_bible_lock")
    assert {item["name"] for item in character["inputs"]} >= {
        "character_id", "canonical_physical_description", "reference_views"
    }
    assert {item["name"] for item in scene["inputs"]} >= {
        "scene_id", "master_scene_reference", "palette_and_lighting_contract"
    }


def test_cinestudio_layout_background_and_clip_handoff_methods_are_searchable():
    repository = TemplateRepository.from_directory(ROOT)
    layout = repository.search(category="ai.workflow", tags=("layout", "look-reference"))
    background = repository.search(category="ai.workflow", tags=("backplate", "camera"))
    handoff = repository.search(category="ai.workflow", tags=("clip-segmentation", "overlap"))
    assert layout[0]["template_id"] == "ai.workflow.layout_look_reference_split"
    assert background[0]["template_id"] == "ai.workflow.background_backplate_camera_contract"
    assert handoff[0]["template_id"] == "ai.workflow.overlap_clip_motion_handoff"
    assert "not the exact 121/25 values" in handoff[0]["evidence"]["model_analysis"]["summary"]


def test_template_recommendations_rank_by_explicit_tags_and_surface_missing_inputs():
    repository = TemplateRepository.from_directory(ROOT)
    results = repository.recommend_templates(
        category="film.preproduction",
        required_tags=("identity-lock",),
        available_inputs=("character_id",),
    )
    assert results
    best = results[0]
    assert best["template"]["template_id"] == "film.character.identity_turnaround_sheet"
    assert best["selection_status"] == "needs_inputs"
    assert "canonical_physical_description" in best["missing_required_inputs"]
    assert best["matched_tags"] == ["identity-lock"]


def test_template_recommendations_mark_complete_inputs_without_executing_template():
    repository = TemplateRepository.from_directory(ROOT)
    results = repository.recommend_templates(
        category="film.preproduction",
        required_tags=("identity-lock",),
        available_inputs=(
            "character_id", "canonical_physical_description",
            "wardrobe_state_id", "reference_views",
        ),
    )
    assert results[0]["inputs_complete"] is True
    assert results[0]["selection_status"] == "ready_for_review"
    assert results[0]["template"]["validation"]["execution_test"] == "not_run"


def test_template_recommendations_validate_limit_and_ignore_discovered_records():
    repository = TemplateRepository.from_directory(ROOT)
    with pytest.raises(TemplateHubError, match="limit"):
        repository.recommend_templates(limit=0)


def test_recommend_for_shot_uses_only_explicit_structured_intent_fields():
    repository = TemplateRepository.from_directory(ROOT)
    intent = StructuredShotIntent(
        task="image_to_video",
        input_mode="image",
        duration_seconds=4,
        source_shot_id="shot-structured-01",
        source_reference_ids=("keyframe-01",),
        scene_context="approved kitchen interior",
        subjects=("approved character A",),
        action_beats=({
            "start_seconds": 0,
            "end_seconds": 2,
            "subject": "character A",
            "action": "turns toward the doorway",
        },),
        camera=CameraPlan(framing="medium close-up", movement="slow push in"),
        sound=SoundPlan(
            effects=("footsteps",)
        ),
        locked_visual_facts=("red coat remains unchanged",),
    )
    results = repository.recommend_for_shot(intent, available_inputs=("shot_intent",))
    ids = {item["template"]["template_id"] for item in results}
    assert "film.shot.beat_prompt_structure" in ids
    assert "film.scene.visual_bible_lock" in ids
    assert all(item["selection_status"] in {"needs_inputs", "ready_for_review"} for item in results)


def test_compose_for_shot_builds_role_stack_and_preserves_creator_locks():
    repository = TemplateRepository.from_directory(ROOT)
    intent = StructuredShotIntent(
        task="image_to_video",
        input_mode="image",
        duration_seconds=4,
        source_shot_id="shot-compose-01",
        source_reference_ids=("keyframe-01",),
        scene_context="approved kitchen interior",
        subjects=("approved character A",),
        action_beats=({
            "start_seconds": 0,
            "end_seconds": 2,
            "subject": "character A",
            "action": "turns toward the doorway",
        },),
        camera=CameraPlan(framing="medium close-up", movement="slow push in"),
        sound=SoundPlan(effects=("footsteps",)),
        locked_visual_facts=("red coat remains unchanged",),
        creator_constraints=("keep the doorway on screen right",),
        forbidden_changes=("do not add another person",),
    )
    plan = repository.compose_for_shot(
        intent,
        available_inputs=("shot_intent", "character_id"),
    )
    assert plan["shot_id"] == "shot-compose-01"
    assert plan["roles"]["scene"]["template_id"] == "film.scene.visual_bible_lock"
    assert plan["roles"]["character"]["template_id"] == "film.character.identity_turnaround_sheet"
    assert plan["roles"]["performance"]["template_id"] == "film.performance.physical_micro_action"
    assert plan["roles"]["camera"]["template_id"] == "film.shot.camera_lens_emotion"
    assert plan["creator_locks"]["locked_visual_facts"] == ["red coat remains unchanged"]
    assert plan["creator_locks"]["forbidden_changes"] == ["do not add another person"]
    assert {"scene", "character", "performance", "camera", "sound", "continuity", "shot_structure"} <= set(plan["required_roles"])
    assert plan["missing_roles"] == []
    assert plan["execution_performed"] is False
    assert plan["review_required"] is True


def test_compose_for_shot_blocks_ready_status_when_required_assets_are_missing():
    repository = TemplateRepository.from_directory(ROOT)
    intent = StructuredShotIntent(
        task="image_to_video",
        input_mode="image",
        duration_seconds=3,
        source_shot_id="shot-compose-02",
        source_reference_ids=("keyframe-02",),
        scene_context="new train station",
        subjects=("main character",),
    )
    plan = repository.compose_for_shot(intent)
    assert plan["status"] == "needs_inputs"
    assert plan["missing_required_inputs"]
    assert all(
        item is None or item["selection_status"] in {"needs_inputs", "ready_for_review"}
        for item in plan["roles"].values()
    )



def test_compose_for_shot_reports_missing_required_template_roles(monkeypatch):
    repository = TemplateRepository.from_directory(ROOT)
    intent = StructuredShotIntent(
        task="image_to_video",
        input_mode="image",
        duration_seconds=3,
        source_shot_id="shot-compose-missing-role",
        source_reference_ids=("keyframe-missing-role",),
        scene_context="an unfamiliar underground archive",
    )
    monkeypatch.setattr(repository, "recommend_for_shot", lambda *args, **kwargs: ())
    plan = repository.compose_for_shot(intent)
    assert plan["status"] == "needs_templates"
    assert plan["required_roles"] == ["continuity", "scene"]
    assert plan["missing_roles"] == ["continuity", "scene"]
    assert plan["selected_template_ids"] == []



def test_compose_for_shot_with_assets_fails_closed_without_real_asset_bindings():
    from cinestage.assets.bible import AssetBible

    repository = TemplateRepository.from_directory(ROOT)
    intent = StructuredShotIntent(
        task="image_to_video",
        input_mode="image",
        duration_seconds=4,
        source_shot_id="shot-asset-gated-01",
        source_reference_ids=("keyframe-01",),
        scene_context="approved kitchen interior",
        subjects=("character A",),
        action_beats=({
            "start_seconds": 0,
            "end_seconds": 2,
            "subject": "character A",
            "action": "turns toward the doorway",
        },),
        camera=CameraPlan(framing="medium close-up", movement="slow push in"),
    )
    plan = repository.compose_for_shot_with_assets(
        intent,
        bible=AssetBible(project_id="p1", bible_id="b1"),
        media_uri_by_reference_id={},
    )
    assert plan["execution_performed"] is False
    assert plan["review_required"] is True
    assert plan["asset_binding"]["ready"] is False
    assert plan["asset_binding"]["missing_inputs"]
    assert plan["status"] == "needs_inputs"
