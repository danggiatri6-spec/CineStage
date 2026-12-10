from types import SimpleNamespace

import pytest

from cinestage.director.compiler_models import AssetReference, DirectorPlan
from cinestage.execution.shot_route_compiler import validate_shared_shot_contract
from cinestage.execution.structured_prompt_compiler import StructuredShotIntent


def make_intent():
    return StructuredShotIntent(
        task="image_to_video", input_mode="image", duration_seconds=5,
        source_shot_id="shot-001", source_reference_ids=("scene-front",),
    )


def make_plan(**updates):
    values = dict(
        plan_version="1", compiler_version="1", intent_id="i1",
        intent_revision_id="i1-r1", intent_sha256="a" * 64,
        task_mode="hybrid", duration_seconds=5, fps=24, aspect_ratio="16:9",
        resolution="1080p", scene_id="scene-1", shot_id="shot-001",
        scene_summary="A room", participants=(), blocking=(), performances=(),
        interactions=(), prop_state_events=(), scene_anchors=(), camera={},
        beats=(), hard_constraints=(), soft_constraints=(),
        asset_references=(AssetReference.model_construct(
            entity_id="room", asset_id="asset-room", version_id="v1",
            asset_type="environment", content_hash="b" * 64,
            reference_images=("scene-front",),
        ),), continuity_requirements=(), findings=(),
    )
    values.update(updates)
    return DirectorPlan.model_construct(**values)


def test_shared_contract_accepts_same_shot_duration_and_asset_references():
    assert validate_shared_shot_contract(make_intent(), make_plan()) == ("scene-front",)


def test_shared_contract_rejects_shot_id_or_duration_drift():
    with pytest.raises(ValueError, match="same shot_id"):
        validate_shared_shot_contract(make_intent(), make_plan(shot_id="shot-002"))
    with pytest.raises(ValueError, match="same shot duration"):
        validate_shared_shot_contract(make_intent(), make_plan(duration_seconds=6))


def test_shared_contract_rejects_unbound_reference_ids():
    plan = make_plan(asset_references=())
    with pytest.raises(ValueError, match="absent from the DirectorPlan asset snapshot"):
        validate_shared_shot_contract(make_intent(), plan)


def test_shared_contract_rejects_unvalidated_plan_objects():
    with pytest.raises(TypeError, match="validated DirectorPlan"):
        validate_shared_shot_contract(make_intent(), SimpleNamespace())
