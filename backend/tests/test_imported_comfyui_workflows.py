from __future__ import annotations

from pathlib import Path

from cinestage.execution.workflow_templates import import_comfyui_workflow


ROOT = Path(__file__).resolve().parents[2]


def test_import_official_ltx_image_to_video_template_as_inert_graph():
    raw = (ROOT / "template-sources/comfyui/api_ltx2_5_i2v.json").read_text()
    workflow = import_comfyui_workflow(
        raw,
        workflow_id="comfyui.ltx2.5.i2v",
        name="Official LTX 2.5 image-to-video template",
        source_format="comfyui_ui",
    )
    assert workflow.source_format == "comfyui_ui"
    assert "LtxApi25ImageToVideo" in workflow.node_classes
    assert "LoadImage" in workflow.node_classes
    assert workflow.source_sha256
    assert "LtxApi25ImageToVideo" in workflow.unresolved_node_classes


def test_import_official_seedance_blockout_template_without_executing_it():
    raw = (ROOT / "template-sources/comfyui/api_seedance2_5_blockout_to_video.json").read_text()
    workflow = import_comfyui_workflow(
        raw,
        workflow_id="comfyui.seedance2.5.blockout",
        name="Official Seedance 2.5 blockout-to-video template",
        source_format="comfyui_ui",
    )
    assert "LoadVideo" in workflow.node_classes
    assert "ByteDance2ReferenceNodeV2" in workflow.node_classes
    assert workflow.graph["nodes"]
    assert workflow.unresolved_node_classes


def test_extract_named_provider_prompt_from_kling_ui_workflow():
    raw = (ROOT / "template-sources/comfyui/api_kling4_i2v.json").read_text()
    workflow = import_comfyui_workflow(
        raw,
        workflow_id="comfyui.kling4.i2v",
        name="Official Kling 4 image-to-video template",
        source_format="comfyui_ui",
    )
    prompt_fields = [field for field in workflow.prompt_fields if field.input_name == "model.prompt"]
    assert len(prompt_fields) == 1
    assert prompt_fields[0].polarity == "unknown"
    assert "hard cuts on the beat" in prompt_fields[0].text


def test_extract_positional_provider_prompt_conservatively_from_ltx_ui_workflow():
    raw = (ROOT / "template-sources/comfyui/api_ltx2_5_i2v.json").read_text()
    workflow = import_comfyui_workflow(
        raw,
        workflow_id="comfyui.ltx2.5.i2v",
        name="Official LTX 2.5 image-to-video template",
        source_format="comfyui_ui",
    )
    prompt_fields = [field for field in workflow.prompt_fields if field.node_class == "LtxApi25ImageToVideo"]
    assert len(prompt_fields) == 1
    assert prompt_fields[0].polarity == "unknown"
    assert "provided start image" in prompt_fields[0].text


def test_extract_named_model_dependencies_from_ui_widget_values():
    raw = """{
      "nodes": [{
        "id": 1,
        "type": "CheckpointLoaderSimple",
        "inputs": [],
        "widgets_values": ["model.safetensors"],
        "widgets_values_named": {"ckpt_name": "model.safetensors"}
      }]
    }"""
    workflow = import_comfyui_workflow(
        raw,
        workflow_id="comfyui.test.dependencies",
        name="Dependency extraction fixture",
        source_format="comfyui_ui",
    )
    checkpoints = [item for item in workflow.dependencies if item.dependency_type == "checkpoint"]
    assert len(checkpoints) == 1
    assert checkpoints[0].name == "model.safetensors"
    assert checkpoints[0].node_ids == ("1",)
