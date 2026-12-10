import pytest
from pydantic import ValidationError

from cinestage.execution.creative_templates import (
    CreativeTemplate, CreativeTemplateRegistry, TemplateProvenance, TemplateSelection,
)


def template(**overrides):
    values = dict(
        template_id="hero-office", version=1, kind="scene",
        name="Modern office confrontation",
        tags=("interior", "office", "dramatic"),
        fields={"location": "modern office", "lighting": "cool window light"},
        required_fields=("location",),
        reference_asset_roles=("character", "location", "prop"),
        compatible_tasks=("image_to_video", "text_to_video"),
        provenance=TemplateProvenance(
            source_name="CineStage original", license_status="original",
        ),
    )
    values.update(overrides)
    return CreativeTemplate(**values)


def test_template_registry_filters_by_kind_task_tags_and_reference_roles():
    registry = CreativeTemplateRegistry((template(),))
    found = registry.select(TemplateSelection(
        kind="scene", task="image_to_video",
        tags=("office", "dramatic"),
        required_reference_roles=("character", "location"),
    ))
    assert [item.template_id for item in found] == ["hero-office"]


def test_template_does_not_match_when_reference_role_is_missing():
    registry = CreativeTemplateRegistry((template(reference_asset_roles=("location",)),))
    found = registry.select(TemplateSelection(
        kind="scene", task="image_to_video",
        required_reference_roles=("character",),
    ))
    assert found == ()


def test_duplicate_template_id_is_rejected():
    item = template()
    with pytest.raises(ValueError, match="already registered"):
        CreativeTemplateRegistry((item, item))


def test_required_fields_must_exist():
    with pytest.raises(ValidationError, match="required template fields missing"):
        template(fields={}, required_fields=("location",))


def test_open_license_must_name_license_and_permissions_need_license():
    with pytest.raises(ValidationError, match="identify the license"):
        TemplateProvenance(source_name="external", license_status="open_license")
    with pytest.raises(ValidationError, match="explicit license_name"):
        TemplateProvenance(source_name="external", commercial_use_allowed=True)


def test_unknown_license_does_not_grant_commercial_rights_by_default():
    item = template(provenance=TemplateProvenance(source_name="External example"))
    assert item.provenance.commercial_use_allowed is False
    assert item.provenance.redistribution_allowed is False
