import json
import pytest

from cinestage.execution.workflow_templates import (
    WorkflowImportError, WorkflowTemplate, import_comfyui_workflow,
)


def test_import_comfyui_api_graph_as_inert_data_and_report_unknown_nodes():
    raw = json.dumps({
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "model.safetensors"}},
        "2": {"class_type": "CustomVideoNode", "inputs": {"frames": ["1", 0]}},
    })
    imported = import_comfyui_workflow(
        raw, workflow_id="demo-i2v", name="Demo I2V",
        known_node_classes=frozenset({"CheckpointLoaderSimple"}),
    )
    assert imported.source_format == "comfyui_api"
    assert imported.node_classes == ("CheckpointLoaderSimple", "CustomVideoNode")
    assert imported.unresolved_node_classes == ("CustomVideoNode",)
    assert imported.dependencies[0].name == "CustomVideoNode"
    assert imported.graph["1"]["inputs"]["ckpt_name"] == "model.safetensors"
    assert len(imported.source_sha256) == 64


def test_import_comfyui_ui_format():
    raw = json.dumps({"nodes": [{"id": 1, "type": "LoadImage", "widgets_values": ["input.png"]}]})
    imported = import_comfyui_workflow(
        raw, workflow_id="ui-demo", name="UI Demo", source_format="comfyui_ui",
        known_node_classes=frozenset({"LoadImage"}),
    )
    assert imported.node_classes == ("LoadImage",)
    assert imported.unresolved_node_classes == ()


def test_reject_invalid_json_and_non_object_root():
    with pytest.raises(WorkflowImportError, match="invalid workflow JSON"):
        import_comfyui_workflow("{", workflow_id="x", name="X")
    with pytest.raises(WorkflowImportError, match="root"):
        import_comfyui_workflow("[]", workflow_id="x", name="X")


def test_reject_malformed_nodes():
    with pytest.raises(WorkflowImportError, match="class_type"):
        import_comfyui_workflow('{"1":{"inputs":{}}}', workflow_id="x", name="X")
    with pytest.raises(WorkflowImportError, match="nodes list"):
        import_comfyui_workflow('{"nodes":[]}', workflow_id="x", name="X")


def test_import_limits_prevent_oversized_or_pathological_graphs():
    raw = json.dumps({"1": {"class_type": "A", "inputs": {}}})
    with pytest.raises(WorkflowImportError, match="size limit"):
        import_comfyui_workflow(raw, workflow_id="x", name="X", max_bytes=2)
    with pytest.raises(WorkflowImportError, match="node-count"):
        import_comfyui_workflow(raw, workflow_id="x", name="X", max_nodes=0)


def test_template_rejects_unresolved_class_not_in_graph():
    with pytest.raises(ValueError, match="must exist"):
        WorkflowTemplate(
            workflow_id="bad", version=1, name="Bad", graph={},
            source_sha256="0" * 64, node_classes=("Known",),
            unresolved_node_classes=("Missing",),
        )
