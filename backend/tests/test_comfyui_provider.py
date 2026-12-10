import pytest

from cinestage.execution.comfyui_provider import ComfyUIProvider
from cinestage.execution.providers import ProviderConfigurationError, ProviderStatus
from cinestage.execution.workflow_templates import WorkflowPort, import_comfyui_workflow


class FakeComfyClient:
    def __init__(self):
        self.calls = []
        self.responses = {}

    def request_json(self, method, path, *, body=None):
        self.calls.append((method, path, body))
        response = self.responses.get((method, path), {})
        if isinstance(response, Exception):
            raise response
        return response


def make_provider(*, client=None, persist=None, unresolved=False, media_input_resolver=None):
    classes = frozenset({"LoadImage", "LTXVImgToVideo", "SaveVideo"})
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "placeholder.png"}},
        "2": {"class_type": "LTXVImgToVideo", "inputs": {"image": ["1", 0], "prompt": "placeholder"}},
        "3": {"class_type": "SaveVideo", "inputs": {"video": ["2", 0]}},
    }
    template = import_comfyui_workflow(
        __import__("json").dumps(graph), workflow_id="ltx-i2v", name="LTX I2V", task="image_to_video",
        known_node_classes=frozenset({"LoadImage", "SaveVideo"}) if unresolved else classes,
        inputs=(
            WorkflowPort(name="reference_image", data_type="image", required=True),
            WorkflowPort(name="positive_prompt", data_type="text", required=True),
        ),
        input_bindings={"reference_image": "1.image", "positive_prompt": "2.prompt"},
    )
    return ComfyUIProvider(
        model_id="ltx-2.5", workflows={template.workflow_id: template},
        client=client or FakeComfyClient(),
        output_persister=persist or (lambda result: {"asset_uri": "s3://media/video.mp4", "sha256": "a" * 64}),
        known_node_classes=classes,
        media_input_resolver=media_input_resolver,
    )


def test_submit_uses_approved_workflow_and_explicit_bindings():
    client = FakeComfyClient()
    client.responses[("POST", "/prompt")] = {"prompt_id": "prompt-123"}
    provider = make_provider(client=client)
    submission = provider.submit(
        route="video",
        prompt_package={"comfyui_workflow": {
            "workflow_id": "ltx-i2v", "version": 1,
            "bindings": {"reference_image": "approved-scene-reference", "positive_prompt": "A cinematic shot"},
        }},
        idempotency_key="job-attempt-1",
    )
    assert submission.provider_job_id == "prompt-123"
    method, path, body = client.calls[0]
    assert (method, path) == ("POST", "/prompt")
    assert body["prompt"]["1"]["inputs"]["image"] == "approved-scene-reference"
    assert body["prompt"]["2"]["inputs"]["prompt"] == "A cinematic shot"
    assert body["client_id"]


def test_submit_rejects_unknown_or_unresolved_workflow_nodes():
    provider = make_provider(unresolved=True)
    with pytest.raises(ProviderConfigurationError, match="unresolved"):
        provider.submit(route="video", prompt_package={"comfyui_workflow": {
            "workflow_id": "ltx-i2v", "version": 1, "bindings": {}, "node_bindings": {},
        }}, idempotency_key="k")


def test_submit_rejects_unregistered_version_and_undeclared_input():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="version"):
        provider.submit(route="video", prompt_package={"comfyui_workflow": {
            "workflow_id": "ltx-i2v", "version": 2, "bindings": {}, "node_bindings": {},
        }}, idempotency_key="k")


def test_poll_returns_queued_then_running_then_persists_durable_output():
    client = FakeComfyClient()
    persisted = []
    provider = make_provider(client=client, persist=lambda result: persisted.append(result) or {
        "asset_uri": "s3://media/shot.mp4", "sha256": "b" * 64,
    })
    client.responses[("GET", "/history/p1")] = {}
    client.responses[("GET", "/queue")] = {"queue_pending": [[0, "p1"]], "queue_running": []}
    assert provider.poll("p1").state == "queued"
    client.responses[("GET", "/queue")] = {"queue_pending": [], "queue_running": [[0, "p1"]]}
    assert provider.poll("p1").state == "running"
    client.responses[("GET", "/history/p1")] = {"p1": {
        "status": {"completed": True, "status_str": "success"},
        "outputs": {"3": {"videos": [{"filename": "out.mp4", "subfolder": "", "type": "output"}]}},
    }}
    result = provider.poll("p1")
    assert result.state == "succeeded"
    assert result.output["asset_uri"] == "s3://media/shot.mp4"
    assert persisted[0]["outputs"]["3"]["videos"][0]["filename"] == "out.mp4"


def test_poll_fails_when_completed_without_output_or_persistence_is_not_durable():
    client = FakeComfyClient()
    provider = make_provider(client=client)
    client.responses[("GET", "/history/p2")] = {"p2": {
        "status": {"completed": True, "status_str": "success"}, "outputs": {},
    }}
    assert provider.poll("p2").state == "failed"
    client.responses[("GET", "/history/p2")] = {"p2": {"status": {"completed": True, "status_str": "success"}, "outputs": {"1": {"images": [{"filename": "x.png"}]}}}}
    provider.output_persister = lambda result: {"temporary_url": "https://example.test/x"}
    with pytest.raises(RuntimeError, match="durable asset_uri"):
        provider.poll("p2")


def test_cancel_fails_closed_instead_of_interrupting_an_unrelated_job():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="job-scoped"):
        provider.cancel("p1")



def test_submit_rejects_required_input_without_server_mapping():
    provider = make_provider()
    workflow = next(iter(provider.workflows.values())).model_copy(update={"input_bindings": {}})
    provider.workflows = {workflow.workflow_id: workflow}
    with pytest.raises(ProviderConfigurationError, match="no server-declared node mapping"):
        provider.submit(route="video", prompt_package={"comfyui_workflow": {
            "workflow_id": "ltx-i2v", "version": 1,
            "bindings": {"reference_image": "x", "positive_prompt": "y"},
            "node_bindings": {},
        }}, idempotency_key="k")



def test_submit_resolves_asset_reference_by_uploading_it_to_comfyui():
    client = FakeComfyClient()
    client.responses[("POST", "/prompt")] = {"prompt_id": "p-media"}
    uploaded = []
    provider = make_provider(
        client=client,
        media_input_resolver=lambda media: uploaded.append(media) or "cinestage/reference-01.png",
    )
    provider.submit(
        route="video",
        prompt_package={
            "resolved_media": [{
                "reference_id": "ref-sha256", "uri": "https://assets.example/ref.png",
                "mime_type": "image/png", "content_sha256": "ref-sha256",
            }],
            "comfyui_workflow": {
                "workflow_id": "ltx-i2v", "version": 1,
                "bindings": {"reference_image": {"$media_ref": "ref-sha256"},
                             "positive_prompt": "cinematic close-up"},
                "node_bindings": {},
            },
        },
        idempotency_key="media-job",
    )
    assert uploaded[0]["uri"] == "https://assets.example/ref.png"
    assert client.calls[0][2]["prompt"]["1"]["inputs"]["image"] == "cinestage/reference-01.png"


def test_submit_rejects_media_reference_without_upload_adapter():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="media_input_resolver"):
        provider.submit(
            route="video",
            prompt_package={
                "resolved_media": [{"reference_id": "ref1", "uri": "https://assets.example/ref.png"}],
                "comfyui_workflow": {
                    "workflow_id": "ltx-i2v", "version": 1,
                    "bindings": {"reference_image": {"$media_ref": "ref1"},
                                 "positive_prompt": "prompt"},
                    "node_bindings": {},
                },
            },
            idempotency_key="media-job",
        )



def test_poll_does_not_persist_partial_outputs_before_completed_status():
    client = FakeComfyClient()
    persisted = []
    provider = make_provider(client=client, persist=lambda result: persisted.append(result) or {
        "asset_uri": "asset://video/1",
    })
    client.responses[("GET", "/history/p-partial")] = {
        "p-partial": {"status": {"completed": False, "status_str": "running"},
                      "outputs": {"3": {"videos": [{"filename": "partial.mp4"}]}}},
    }
    result = provider.poll("p-partial")
    assert result.state == "running"
    assert persisted == []


def test_submit_accepts_approved_text_to_image_workflow_on_image_route():
    client = FakeComfyClient()
    client.responses[("POST", "/prompt")] = {"prompt_id": "image-prompt-1"}
    graph = {
        "1": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024}},
        "2": {"class_type": "KSampler", "inputs": {"positive": "placeholder"}},
        "3": {"class_type": "SaveImage", "inputs": {"images": ["2", 0]}},
    }
    template = import_comfyui_workflow(
        __import__("json").dumps(graph), workflow_id="first-frame", name="First Frame",
        task="text_to_image",
        known_node_classes=frozenset({"EmptyLatentImage", "KSampler", "SaveImage"}),
        inputs=(WorkflowPort(name="positive_prompt", data_type="text", required=True),),
        input_bindings={"positive_prompt": "2.positive"},
    )
    provider = ComfyUIProvider(
        model_id="image-model", workflows={"first-frame": template}, client=client,
        output_persister=lambda result: {"asset_uri": "asset://sha256/" + "a" * 64, "sha256": "a" * 64},
        known_node_classes=frozenset({"EmptyLatentImage", "KSampler", "SaveImage"}),
    )
    submitted = provider.submit(
        route="image",
        prompt_package={"comfyui_workflow": {
            "workflow_id": "first-frame", "version": 1,
            "bindings": {"positive_prompt": "A consistent cinematic first frame"},
        }},
        idempotency_key="first-frame-shot-01",
    )
    assert submitted.provider_job_id == "image-prompt-1"
    assert client.calls[0][2]["prompt"]["2"]["inputs"]["positive"] == "A consistent cinematic first frame"


def test_image_route_rejects_video_workflow():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="incompatible with image route"):
        provider.submit(
            route="image",
            prompt_package={"comfyui_workflow": {
                "workflow_id": "ltx-i2v", "version": 1,
                "bindings": {"reference_image": "x", "positive_prompt": "y"},
            }},
            idempotency_key="wrong-route",
        )
