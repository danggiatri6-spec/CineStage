import hashlib
import json
import struct

import pytest

from cinestage.execution.comfyui_first_frame_runtime import ComfyUIFirstFrameRuntime
from cinestage.execution.workflow_templates import WorkflowPort, import_comfyui_workflow


class FakeClient:
    def __init__(self, png):
        self.png = png
        self.calls = []
    def upload_image(self, content, *, filename, mime_type, subfolder):
        self.calls.append(("upload", filename, mime_type, subfolder, content))
        return filename
    def request_json(self, method, path, *, body=None):
        self.calls.append((method, path, body))
        if method == "POST":
            return {"prompt_id": "prompt-1"}
        return {"prompt-1": {
            "status": {"completed": True, "status_str": "success"},
            "outputs": {"4": {"images": [{"filename": "first.png", "subfolder": "", "type": "output"}]}},
        }}
    def download_image(self, *, filename, subfolder, image_type):
        self.calls.append(("download", filename, subfolder, image_type))
        return self.png


def png_bytes(width=1280, height=720):
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", width, height)


def make_workflow():
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "placeholder"}},
        "2": {"class_type": "ImageComposer", "inputs": {"image": ["1", 0], "prompt": ""}},
        "4": {"class_type": "SaveImage", "inputs": {"images": ["2", 0]}},
    }
    return import_comfyui_workflow(
        json.dumps(graph), workflow_id="first-frame-v1", name="First frame",
        task="image_to_image",
        known_node_classes=frozenset({"LoadImage", "ImageComposer", "SaveImage"}),
        inputs=(
            WorkflowPort(name="reference_0", data_type="image", required=True),
            WorkflowPort(name="composition_instruction", data_type="text", required=True),
        ),
        input_bindings={"reference_0": "1.image", "composition_instruction": "2.prompt"},
    )


def test_runtime_uploads_hash_pinned_reference_executes_downloads_and_persists():
    source = png_bytes()
    output = png_bytes()
    client = FakeClient(output)
    persisted = []
    runtime = ComfyUIFirstFrameRuntime(
        client=client, workflow=make_workflow(),
        reference_loader=lambda ref: source,
        output_persister=lambda content, metadata: persisted.append((content, metadata)) or {
            "uri": "https://assets.example/composite.png", "content_sha256": metadata["content_sha256"],
        },
        poll_interval_seconds=0.001, timeout_seconds=1,
    )
    handle = runtime.resolve_reference({
        "reference_id": "character", "content_sha256": hashlib.sha256(source).hexdigest(),
    })
    result = runtime.execute_and_persist(
        workflow_id="first-frame-v1", workflow_version=1,
        graph={"1": {"inputs": {"image": handle}}},
        idempotency_key="first-frame:test", expected_width=1280, expected_height=720,
        source_reference_ids=("character", "scene"),
        source_reference_hashes=("a" * 64, "b" * 64),
    )
    assert handle.startswith("cs-")
    assert any(call[0] == "POST" and call[1] == "/prompt" for call in client.calls)
    assert any(call[0] == "download" for call in client.calls)
    assert persisted[0][0] == output
    assert result["content_sha256"] == hashlib.sha256(output).hexdigest()
    assert result["source_reference_ids"] == ["character", "scene"]


def test_runtime_rejects_reference_hash_mismatch_before_upload():
    source = png_bytes()
    client = FakeClient(png_bytes())
    runtime = ComfyUIFirstFrameRuntime(
        client=client, workflow=make_workflow(),
        reference_loader=lambda ref: source,
        output_persister=lambda content, metadata: {},
    )
    with pytest.raises(RuntimeError, match="content hash"):
        runtime.resolve_reference({"content_sha256": "0" * 64})
    assert not client.calls


def test_runtime_rejects_wrong_output_dimensions_before_persistence():
    client = FakeClient(png_bytes(640, 360))
    persisted = []
    runtime = ComfyUIFirstFrameRuntime(
        client=client, workflow=make_workflow(),
        reference_loader=lambda ref: png_bytes(),
        output_persister=lambda content, metadata: persisted.append(content) or {
            "uri": "https://assets.example/x.png", "content_sha256": metadata["content_sha256"],
        },
        poll_interval_seconds=0.001, timeout_seconds=1,
    )
    with pytest.raises(RuntimeError, match="dimensions"):
        runtime.execute_and_persist(
            workflow_id="first-frame-v1", workflow_version=1, graph={},
            idempotency_key="x", expected_width=1280, expected_height=720,
            source_reference_ids=("a", "b"), source_reference_hashes=("a" * 64, "b" * 64),
        )
    assert persisted == []


def test_runtime_persists_image_through_content_addressed_store(tmp_path):
    from cinestage.execution.comfyui_image_output import ComfyUIImageOutputPersister, StoredImageStore

    output = png_bytes()
    client = FakeClient(output)
    store = StoredImageStore(tmp_path, public_uri_base="https://media.example/first-frames")
    persister = ComfyUIImageOutputPersister(store=store)
    runtime = ComfyUIFirstFrameRuntime(
        client=client, workflow=make_workflow(),
        reference_loader=lambda ref: png_bytes(),
        output_persister=persister,
        poll_interval_seconds=0.001, timeout_seconds=1,
    )
    result = runtime.execute_and_persist(
        workflow_id="first-frame-v1", workflow_version=1,
        graph={}, idempotency_key="persisted-first-frame",
        expected_width=1280, expected_height=720,
        source_reference_ids=("character", "scene"),
        source_reference_hashes=("a" * 64, "b" * 64),
    )
    assert result["uri"].startswith("https://media.example/first-frames/")
    assert store.read_image(result["content_sha256"]) == output
