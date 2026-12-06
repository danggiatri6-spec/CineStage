import pytest

from cinestage.celstudio.compat import (
    CelStudioCompatibilityError, attach_extension, load_native_project,
    verify_native_unchanged,
)


def test_round_trip_preserves_unknown_native_fields():
    source = {"project_id": "p-1", "script": {"scenes": []}, "custom_upstream": {"x": 1}}
    envelope = load_native_project(source)
    result = envelope.to_document()
    assert result["custom_upstream"] == {"x": 1}
    assert result["script"] == {"scenes": []}
    assert "cinestage" in result
    assert verify_native_unchanged(envelope)


def test_extension_does_not_mutate_native_project():
    envelope = load_native_project({"id": "p-2", "scenes": []})
    updated = attach_extension(envelope, namespace="director", payload={"revision": "r1"})
    assert updated.project == envelope.project
    assert updated.extension["director"] == {"revision": "r1"}
    assert verify_native_unchanged(updated)


def test_rejects_unrecognized_document():
    with pytest.raises(CelStudioCompatibilityError):
        load_native_project({"hello": "world"})


def test_rejects_invalid_extension_namespace():
    envelope = load_native_project({"project_id": "p-3"})
    with pytest.raises(CelStudioCompatibilityError):
        attach_extension(envelope, namespace="director.v1", payload={})
