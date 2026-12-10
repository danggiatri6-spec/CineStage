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
