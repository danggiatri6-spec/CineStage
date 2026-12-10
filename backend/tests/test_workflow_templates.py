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
    custom_node = next(dep for dep in imported.dependencies if dep.dependency_type == "custom_node")
    checkpoint = next(dep for dep in imported.dependencies if dep.dependency_type == "checkpoint")
    assert custom_node.name == "CustomVideoNode"
    assert checkpoint.name == "model.safetensors"
    assert checkpoint.node_ids == ("1",)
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


def test_extract_prompt_text_and_only_infer_polarity_from_explicit_cues():
    raw = json.dumps({
        "1": {"class_type": "CLIPTextEncode", "_meta": {"title": "Positive Prompt"},
              "inputs": {"text": "A cinematic close-up, slow dolly in"}},
        "2": {"class_type": "CLIPTextEncode", "_meta": {"title": "Negative Prompt"},
              "inputs": {"text": "blur, artifacts, extra fingers"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "unlabelled prompt text"}},
    })
    imported = import_comfyui_workflow(raw, workflow_id="prompt-demo", name="Prompt Demo")
    assert [(field.node_id, field.polarity) for field in imported.prompt_fields] == [
        ("1", "positive"), ("2", "negative"), ("3", "unknown")
    ]
    assert imported.prompt_fields[0].text.startswith("A cinematic close-up")


def test_extract_model_and_lora_dependencies_without_executing_graph():
    raw = json.dumps({
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "film-model.safetensors"}},
        "2": {"class_type": "LoraLoader", "inputs": {"lora_name": "motion-style.safetensors"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "vae.safetensors"}},
    })
    imported = import_comfyui_workflow(raw, workflow_id="deps", name="Dependencies")
    pairs = {(dep.dependency_type, dep.name) for dep in imported.dependencies}
    assert ("checkpoint", "film-model.safetensors") in pairs
    assert ("lora", "motion-style.safetensors") in pairs
    assert ("vae", "vae.safetensors") in pairs
    assert all(dep.node_ids for dep in imported.dependencies if dep.dependency_type != "custom_node")


def test_ui_prompt_widgets_are_retained_with_unknown_polarity():
    raw = json.dumps({"nodes": [{
        "id": 8, "type": "CLIPTextEncode", "widgets_values": ["A woman turns toward the window"]
    }]})
    imported = import_comfyui_workflow(
        raw, workflow_id="ui-prompt", name="UI Prompt", source_format="comfyui_ui"
    )
    assert len(imported.prompt_fields) == 1
    assert imported.prompt_fields[0].polarity == "unknown"
    assert imported.prompt_fields[0].text == "A woman turns toward the window"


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
