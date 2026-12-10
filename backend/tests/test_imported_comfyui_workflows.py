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
