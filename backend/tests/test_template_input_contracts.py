from __future__ import annotations

import pytest

from cinestage.assets.bible import AssetKind
from cinestage.execution.template_input_contracts import compile_template_input_contracts


def test_compile_typed_template_inputs_and_merge_required_flags():
    result = compile_template_input_contracts([
        {"template_id": "a", "inputs": [
            {"name": "scene_refs", "kind": "image_set", "required": False},
            {"name": "duration", "kind": "seconds", "required": True},
        ]},
        {"template_id": "b", "inputs": [
            {"name": "scene_refs", "kind": "image_set", "required": True,
             "asset_kind": "environment"},
        ]},
    ])
    by_name = {item.name: item for item in result}
    assert by_name["scene_refs"].media is True
    assert by_name["scene_refs"].allow_multiple is True
    assert by_name["scene_refs"].expected_asset_kind == AssetKind.ENVIRONMENT
    assert by_name["scene_refs"].required is True
    assert by_name["duration"].media is False


def test_compile_rejects_same_name_with_conflicting_kinds():
    with pytest.raises(ValueError, match="conflicting declarations"):
        compile_template_input_contracts([
            {"template_id": "a", "inputs": [{"name": "reference", "kind": "image"}]},
            {"template_id": "b", "inputs": [{"name": "reference", "kind": "text"}]},
        ])


def test_compile_rejects_unknown_kinds_instead_of_treating_them_as_text():
    with pytest.raises(ValueError, match="unsupported input kind"):
        compile_template_input_contracts([
            {"template_id": "a", "inputs": [{"name": "mystery", "kind": "magic"}]},
        ])


def test_compile_accepts_catalog_scalar_contract_kinds():
    result = compile_template_input_contracts([
        {"template_id": "scene", "inputs": [
            {"name": "scene_id", "kind": "stable_id", "required": True},
            {"name": "visual_contract", "kind": "visual_contract", "required": True},
            {"name": "asset_manifest", "kind": "asset_manifest", "required": False},
        ]},
    ])
    by_name = {item.name: item for item in result}
    assert by_name["scene_id"].media is False
    assert by_name["scene_id"].required is True
    assert by_name["visual_contract"].kind == "visual_contract"
    assert by_name["asset_manifest"].kind == "asset_manifest"


def test_compile_merges_unspecified_asset_kind_with_specific_kind_but_rejects_two_conflicts():
    result = compile_template_input_contracts([
        {"template_id": "a", "inputs": [
            {"name": "scene_refs", "kind": "image_set", "required": False},
        ]},
        {"template_id": "b", "inputs": [
            {"name": "scene_refs", "kind": "image_set", "required": True,
             "asset_kind": "environment"},
        ]},
    ])
    assert result[0].expected_asset_kind == AssetKind.ENVIRONMENT
    assert result[0].required is True
    with pytest.raises(ValueError, match="conflicting asset kinds"):
        compile_template_input_contracts([
            {"template_id": "a", "inputs": [
                {"name": "reference", "kind": "image", "asset_kind": "environment"},
            ]},
            {"template_id": "b", "inputs": [
                {"name": "reference", "kind": "image", "asset_kind": "character"},
            ]},
        ])
