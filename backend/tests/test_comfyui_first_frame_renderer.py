import json
import pytest

from cinestage.execution.comfyui_first_frame_renderer import ComfyUIFirstFrameRenderer
from cinestage.execution.first_frame_composer import FirstFrameRequest, FrameReference, MultiReferenceFirstFrameComposer
from cinestage.execution.workflow_templates import WorkflowPort, import_comfyui_workflow


def make_request():
    return FirstFrameRequest(
        project_id="p1", episode_id="e1", shot_id="s1",
        references=(
            FrameReference(reference_id="char", asset_id="hero", asset_version_id="v3", role="identity",
                content_sha256="a" * 64, uri="https://assets.example/hero.png", approved=True),
            FrameReference(reference_id="scene", asset_id="room", asset_version_id="v2", role="environment",
                content_sha256="b" * 64, uri="https://assets.example/room.png", approved=True),
        ),
        composition_instruction="Hero stands beside the window, medium shot.",
        locked_facts=("face", "coat", "window position"), forbidden_changes=("no extra people",),
    )


def make_workflow():
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "placeholder-a.png"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "placeholder-b.png"}},
        "3": {"class_type": "ImageComposer", "inputs": {
            "identity": ["1", 0], "environment": ["2", 0],
            "instruction": "", "locks": "", "negative": "",
        }},
        "4": {"class_type": "SaveImage", "inputs": {"images": ["3", 0]}},
    }
    return import_comfyui_workflow(
        json.dumps(graph), workflow_id="first-frame-v1", name="First frame composition",
        task="image_to_image", known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
        inputs=tuple(WorkflowPort(name=name, data_type="text" if name in {
            "composition_instruction", "locked_facts", "forbidden_changes"} else "image", required=True)
            for name in ("reference_0", "reference_1", "composition_instruction", "locked_facts", "forbidden_changes")),
        input_bindings={
            "reference_0": "1.image", "reference_1": "2.image",
            "composition_instruction": "3.instruction", "locked_facts": "3.locks",
            "forbidden_changes": "3.negative",
        },
    )


def test_renderer_executes_approved_graph_and_preserves_provenance():
    calls, resolved = [], []
    def execute(**kwargs):
        calls.append(kwargs)
        return {
            "uri": "https://media.example/composite.png", "content_sha256": "c" * 64,
            "mime_type": "image/png", "width": kwargs["expected_width"], "height": kwargs["expected_height"],
            "source_reference_ids": ["char", "scene"], "source_reference_hashes": ["a" * 64, "b" * 64],
        }
    renderer = ComfyUIFirstFrameRenderer(
        workflow=make_workflow(), known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
        execute_and_persist=execute,
        resolve_reference=lambda ref: resolved.append(ref) or f"uploaded/{ref['reference_id']}.png",
    )
    review = MultiReferenceFirstFrameComposer(renderer).prepare(make_request(), review_id="r1")
    assert review.status == "pending_review"
    assert calls[0]["graph"]["1"]["inputs"]["image"] == "uploaded/char.png"
    assert calls[0]["graph"]["2"]["inputs"]["image"] == "uploaded/scene.png"
    assert calls[0]["graph"]["3"]["inputs"]["locks"] == "face\\ncoat\\nwindow position"
    assert calls[0]["graph"]["3"]["inputs"]["negative"] == "no extra people"
    assert review.artifact.source_reference_ids == ("char", "scene")
    assert [item["content_sha256"] for item in resolved] == ["a" * 64, "b" * 64]


def test_renderer_rejects_incomplete_output_descriptor():
    renderer = ComfyUIFirstFrameRenderer(
        workflow=make_workflow(), known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
        execute_and_persist=lambda **kwargs: {"temporary_url": "https://tmp.example/x.png"},
        resolve_reference=lambda ref: "uploaded.png",
    )
    with pytest.raises(RuntimeError, match="omitted artifact fields"):
        renderer.render(make_request())


def test_renderer_rejects_unknown_node_classes():
    with pytest.raises(ValueError, match="allow-list"):
        ComfyUIFirstFrameRenderer(
            workflow=make_workflow(), known_node_classes=frozenset(),
            execute_and_persist=lambda **kwargs: {}, resolve_reference=lambda ref: "uploaded.png",
        )



def test_renderer_idempotency_changes_when_shot_direction_changes():
    calls = []
    def execute(**kwargs):
        calls.append(kwargs)
        return {
            "uri": "https://media.example/composite.png", "content_sha256": "c" * 64,
            "mime_type": "image/png", "width": kwargs["expected_width"], "height": kwargs["expected_height"],
            "source_reference_ids": ["char", "scene"], "source_reference_hashes": ["a" * 64, "b" * 64],
        }
    renderer = ComfyUIFirstFrameRenderer(
        workflow=make_workflow(), known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
        execute_and_persist=execute, resolve_reference=lambda ref: f"uploaded/{ref['reference_id']}.png",
    )
    request = make_request()
    renderer.render(request)
    revised = request.model_copy(update={"composition_instruction": "Hero sits beside the window, close-up."})
    renderer.render(revised)
    assert calls[0]["idempotency_key"] != calls[1]["idempotency_key"]


def test_renderer_rejects_empty_asset_resolution():
    renderer = ComfyUIFirstFrameRenderer(
        workflow=make_workflow(), known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
        execute_and_persist=lambda **kwargs: {},
        resolve_reference=lambda ref: " ",
    )
    with pytest.raises(RuntimeError, match="no ComfyUI image handle"):
        renderer.render(make_request())


def test_renderer_rejects_non_contiguous_reference_ports_at_startup():
    workflow = make_workflow().model_copy(update={
        "input_bindings": {
            "reference_0": "1.image",
            "reference_2": "2.image",
            "composition_instruction": "3.instruction",
            "locked_facts": "3.locks",
            "forbidden_changes": "3.negative",
        }
    })
    with pytest.raises(ValueError, match="contiguous reference_0"):
        ComfyUIFirstFrameRenderer(
            workflow=workflow, known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
            execute_and_persist=lambda **kwargs: {},
            resolve_reference=lambda ref: "uploaded.png",
        )
