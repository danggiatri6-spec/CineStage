from __future__ import annotations

import pytest

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetRecord, AssetReferenceImage, AssetVersion, ReferenceRole,
)
from cinestage.execution.template_asset_binding import TemplateAssetInput, bind_template_inputs


def sample_bible(*, approved=True, locked=True, reference_approved=True, kind=AssetKind.ENVIRONMENT):
    digest = "a" * 64
    version = AssetVersion(
        version_id="scene-v1", version_number=1, approved=approved, locked=locked,
        reference_images=(
            AssetReferenceImage(
                reference_id="scene-front", asset_version_id="scene-v1", role=ReferenceRole.ENVIRONMENT,
                content_sha256=digest, approved=reference_approved,
            ),
        ),
    )
    asset = AssetRecord(
        asset_id="asset-scene-1", entity_id="scene-kitchen", kind=kind,
        canonical_name="Kitchen", versions=(version,), active_version_id="scene-v1",
    )
    return AssetBible(project_id="project-1", bible_id="bible-1", assets=(asset,))


def sample_binding(kind=AssetKind.ENVIRONMENT):
    return TemplateAssetInput(
        input_name="scene_reference", entity_id="scene-kitchen",
        reference_id="scene-front", expected_kind=kind,
    )


def test_template_asset_binding_uses_only_approved_content_addressed_active_assets():
    result = bind_template_inputs(
        sample_bible(), required_input_names=("scene_reference",),
        asset_bindings=(sample_binding(),),
        media_uri_by_reference_id={"scene-front": "https://media.example/signed/ref"},
    )
    assert result.ready is True
    assert result.available_inputs == ("scene_reference",)
    assert result.missing_inputs == ()
    assert result.bound_assets[0].asset_version_id == "scene-v1"
    assert result.bound_assets[0].content_sha256 == "a" * 64


def test_template_asset_binding_rejects_unapproved_active_version():
    with pytest.raises(ValueError, match="approved active version"):
        bind_template_inputs(
            sample_bible(approved=False), required_input_names=("scene_reference",),
            asset_bindings=(sample_binding(),),
            media_uri_by_reference_id={"scene-front": "https://media.example/ref"},
        )


def test_template_asset_binding_rejects_unapproved_reference_image():
    with pytest.raises(ValueError, match="not approved"):
        bind_template_inputs(
            sample_bible(reference_approved=False), required_input_names=("scene_reference",),
            asset_bindings=(sample_binding(),),
            media_uri_by_reference_id={"scene-front": "https://media.example/ref"},
        )


def test_template_asset_binding_rejects_wrong_asset_kind_and_insecure_uri():
    with pytest.raises(ValueError, match="not prop"):
        bind_template_inputs(
            sample_bible(), required_input_names=("scene_reference",),
            asset_bindings=(sample_binding(AssetKind.PROP),),
            media_uri_by_reference_id={"scene-front": "https://media.example/ref"},
        )
    with pytest.raises(ValueError, match="HTTPS"):
        bind_template_inputs(
            sample_bible(), required_input_names=("scene_reference",),
            asset_bindings=(sample_binding(),),
            media_uri_by_reference_id={"scene-front": "http://media.example/ref"},
        )


def test_template_asset_binding_requires_explicit_creator_decision_for_non_asset_input():
    missing = bind_template_inputs(
        sample_bible(), required_input_names=("emotional_turn",),
        media_uri_by_reference_id={},
    )
    assert missing.ready is False
    assert missing.missing_inputs == ("emotional_turn",)
    ready = bind_template_inputs(
        sample_bible(), required_input_names=("emotional_turn",),
        media_uri_by_reference_id={},
        creator_decisions={"emotional_turn": "The actor notices the empty chair."},
    )
    assert ready.ready is True
    assert ready.available_inputs == ("emotional_turn",)


def test_template_asset_binding_rejects_duplicate_reference_within_input_and_undeclared_inputs():
    with pytest.raises(ValueError, match="repeats the same asset reference"):
        bind_template_inputs(
            sample_bible(), required_input_names=("scene_reference",),
            asset_bindings=(
                TemplateAssetInput("scene_reference", "scene-kitchen", "scene-front", AssetKind.ENVIRONMENT, allow_multiple=True),
                TemplateAssetInput("scene_reference", "scene-kitchen", "scene-front", AssetKind.ENVIRONMENT, allow_multiple=True),
            ),
            media_uri_by_reference_id={"scene-front": "https://media.example/ref"},
        )
    with pytest.raises(ValueError, match="undeclared input"):
        bind_template_inputs(
            sample_bible(), required_input_names=("scene_reference",),
            asset_bindings=(TemplateAssetInput(
                input_name="not_declared", entity_id="scene-kitchen",
                reference_id="scene-front", expected_kind=AssetKind.ENVIRONMENT,
            ),), media_uri_by_reference_id={},
        )


def test_template_asset_binding_supports_multi_view_image_sets_and_opaque_reference_ids():
    digest = "b" * 64
    version = AssetVersion(
        version_id="scene-v1", version_number=1, approved=True, locked=True,
        reference_images=(
            AssetReferenceImage(
                reference_id="scene-front", asset_version_id="scene-v1",
                role=ReferenceRole.ENVIRONMENT, content_sha256="a" * 64, approved=True,
            ),
            AssetReferenceImage(
                reference_id="scene-side", asset_version_id="scene-v1",
                role=ReferenceRole.DETAIL, content_sha256=digest, approved=True,
            ),
        ),
    )
    asset = AssetRecord(
        asset_id="asset-scene-1", entity_id="scene-kitchen", kind=AssetKind.ENVIRONMENT,
        canonical_name="Kitchen", versions=(version,), active_version_id="scene-v1",
    )
    bible = AssetBible(project_id="project-1", bible_id="bible-1", assets=(asset,))
    result = bind_template_inputs(
        bible, required_input_names=("scene_viewpoints",),
        asset_bindings=(
            TemplateAssetInput("scene_viewpoints", "scene-kitchen", "scene-front", AssetKind.ENVIRONMENT, allow_multiple=True),
            TemplateAssetInput("scene_viewpoints", "scene-kitchen", "scene-side", AssetKind.ENVIRONMENT, allow_multiple=True),
        ),
        media_uri_by_reference_id={
            "scene-front": "https://media.example/front",
            "scene-side": "https://media.example/side",
        },
    )
    assert result.ready is True
    assert result.available_inputs == ("scene_viewpoints",)
    assert len(result.bound_assets) == 2
    assert {item.reference_id for item in result.bound_assets} == {"scene-front", "scene-side"}
    assert {item.content_sha256 for item in result.bound_assets} == {"a" * 64, "b" * 64}



def test_template_asset_binding_rejects_text_decision_for_media_input():
    with pytest.raises(ValueError, match="media inputs must be satisfied"):
        bind_template_inputs(
            sample_bible(), required_input_names=("scene_reference",),
            media_input_names=("scene_reference",),
            media_uri_by_reference_id={},
            creator_decisions={"scene_reference": "a kitchen"},
        )


def test_optional_template_asset_can_be_bound_without_becoming_required():
    result = bind_template_inputs(
        sample_bible(), required_input_names=(),
        optional_input_names=("scene_reference",),
        asset_bindings=(sample_binding(),),
        media_uri_by_reference_id={"scene-front": "https://media.example/ref"},
        media_input_names=("scene_reference",),
    )
    assert result.ready is True
    assert result.missing_inputs == ()
    assert result.available_inputs == ("scene_reference",)
    assert len(result.bound_assets) == 1
