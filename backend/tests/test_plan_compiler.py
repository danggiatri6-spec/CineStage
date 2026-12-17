import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from cinestage.director.compiler_models import AssetBinding, AssetSnapshot, CompilationRequest, ProviderCapabilities
from cinestage.director.plan_compiler import DirectorPlanCompilationError, compile_director_plan

FIXTURE = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
FIXTURE["status"] = "approved"

def snapshot():
    return AssetSnapshot(snapshot_id="snapshot-01", version="3", assets=(
        AssetBinding(entity_id="woman", asset_id="char-w", version_id="char-woman-v3", asset_type="character", name="Woman", description="Short dark hair, blue coat", content_hash="sha-w", reference_images=("asset://woman/front.png",)),
        AssetBinding(entity_id="man", asset_id="char-m", version_id="char-man-v2", asset_type="character", name="Man", description="Brown jacket", content_hash="sha-m", reference_images=("asset://man/front.png",)),
        AssetBinding(entity_id="cup-v1", asset_id="prop-cup", version_id="cup-v1", asset_type="prop", name="Ceramic cup", description="Small white ceramic cup", content_hash="sha-cup"),
    ))

def caps(**kwargs):
    values = dict(provider_id="test-provider", model_id="test-model", capability_version="2026-01", supported_modes=("keyframe", "video"))
    values.update(kwargs)
    return ProviderCapabilities(**values)

def test_video_is_independent_of_keyframes():
    result = compile_director_plan(FIXTURE, snapshot(), caps(), CompilationRequest(mode="video"))
    assert [r.route for r in result.routes] == ["video"]
    assert result.routes[0].enabled
    assert result.routes[0].prompt_package.task_parameters["keyframe_count"] is None

def test_keyframe_is_independent_of_video():
    result = compile_director_plan(FIXTURE, snapshot(), caps(supported_modes=("keyframe",)), CompilationRequest(mode="keyframe", keyframe_count=9))
    assert result.routes[0].enabled
    assert result.routes[0].prompt_package.task_parameters["duration_seconds"] is None

def test_hybrid_has_two_equal_routes_and_optional_stage():
    result = compile_director_plan(FIXTURE, snapshot(), caps(), CompilationRequest(mode="hybrid"))
    assert [r.route for r in result.routes] == ["keyframe", "video", "animation_stage"]
    assert result.routes[0].enabled and result.routes[1].enabled and not result.routes[2].enabled

def test_stage_can_be_explicitly_enabled_only_in_hybrid():
    result = compile_director_plan(FIXTURE, snapshot(), caps(), CompilationRequest(mode="hybrid", include_animation_stage=True))
    assert result.routes[-1].enabled
    with pytest.raises(ValidationError):
        CompilationRequest(mode="video", include_animation_stage=True)

def test_unsupported_interaction_is_not_silently_dropped():
    result = compile_director_plan(FIXTURE, snapshot(), caps(supported_fields=("participants", "camera", "beats", "blocking", "performances")), CompilationRequest(mode="video"))
    assert result.compilation_blocked and result.requires_director_review
    assert not result.routes[0].enabled
    assert any(f.path == "interactions" for f in result.findings)

def test_provenance_hashes_and_handoff_semantics_are_preserved():
    result = compile_director_plan(FIXTURE, snapshot(), caps(), CompilationRequest(mode="video"))
    package = result.routes[0].prompt_package
    assert len(package.intent_sha256) == 64 and len(package.asset_snapshot_sha256) == 64
    assert package.asset_bindings[0].version_id
    assert "transfers from man to woman only at 3.8 seconds" in package.positive_prompt

def test_only_approved_or_locked_intents_compile():
    data = dict(FIXTURE); data["status"] = "draft"
    with pytest.raises(DirectorPlanCompilationError):
        compile_director_plan(data, snapshot(), caps(), CompilationRequest(mode="video"))

def test_duration_over_cap_blocks_instead_of_truncating():
    result = compile_director_plan(FIXTURE, snapshot(), caps(max_duration_seconds=3), CompilationRequest(mode="video"))
    assert result.compilation_blocked
    assert any(f.code == "provider.duration_exceeded" for f in result.findings)

def test_duplicate_asset_entity_bindings_rejected():
    item = snapshot().assets[0]
    with pytest.raises(ValidationError):
        AssetSnapshot(snapshot_id="dup", version="1", assets=(item, item))

def test_negative_prompt_notes_are_preserved_when_provider_has_no_negative_field():
    result = compile_director_plan(FIXTURE, snapshot(), caps(supports_negative_prompt=False),
        CompilationRequest(mode="video", negative_prompt_notes=("Do not obscure the cup.",)))
    package = result.routes[0].prompt_package
    assert package.negative_prompt == ""
    assert "Do not obscure the cup." in package.positive_prompt
    assert any(f.code == "provider.negative_prompt_folded" for f in result.findings)

def test_hard_constraints_and_prop_timeline_are_in_neutral_plan_and_prompt():
    result = compile_director_plan(FIXTURE, snapshot(), caps(), CompilationRequest(mode="video"))
    plan = result.plan
    package = result.routes[0].prompt_package
    assert len(plan.hard_constraints) == 2
    assert len(plan.prop_state_events) == 2
    assert "handoff_visible_in_frame" in package.positive_prompt
    assert "prop-cup-transferred" in package.positive_prompt

def test_character_asset_version_mismatch_blocks_compilation():
    data = snapshot().model_dump()
    data["assets"][0]["version_id"] = "stale-character-version"
    stale = type(snapshot()).model_validate(data)
    result = compile_director_plan(FIXTURE, stale, caps(), CompilationRequest(mode="video"))
    assert result.compilation_blocked
    assert any(f.code == "asset.character_version_mismatch" for f in result.findings)


def test_authoritative_revision_status_allows_compiling_approved_snapshot_without_mutating_content():
    data = dict(FIXTURE)
    data["status"] = "draft"  # immutable authored payload retains its original status
    result = compile_director_plan(
        data, snapshot(), caps(), CompilationRequest(mode="video"),
        revision_status="approved",
    )
    assert result.plan.intent_revision_id == data["revision_id"]
    assert data["status"] == "draft"
