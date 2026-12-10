import pytest

from cinestage.execution.ltx_provider import LtxVideoProvider
from cinestage.execution.providers import ProviderConfigurationError


class FakeLtxClient:
    def __init__(self):
        self.calls = []
        self.responses = {}

    def request_json(self, method, path, *, body=None, headers=None):
        self.calls.append((method, path, body, headers))
        response = self.responses.get((method, path), {})
        if isinstance(response, Exception):
            raise response
        return response


def make_provider(*, client=None, persist=None):
    return LtxVideoProvider(
        model_id="ltx-2-5-fast",
        client=client or FakeLtxClient(),
        output_persister=persist or (lambda result: {"asset_uri": "s3://media/ltx.mp4"}),
    )


def test_submit_text_to_video_uses_vendor_idempotency_and_persists_endpoint():
    client = FakeLtxClient()
    client.responses[("POST", "/v2/text-to-video")] = {"id": "job-123"}
    provider = make_provider(client=client)
    submission = provider.submit(
        route="video",
        prompt_package={"positive_prompt": "A cinematic tracking shot"},
        idempotency_key="cinestage-job-1",
    )
    assert submission.provider_job_id == "text-to-video:job-123"
    method, path, body, headers = client.calls[0]
    assert (method, path) == ("POST", "/v2/text-to-video")
    assert body["prompt"] == "A cinematic tracking shot"
    assert headers["Idempotency-Key"] == "cinestage-job-1"


def test_submit_image_to_video_uses_only_resolved_approved_reference():
    client = FakeLtxClient()
    client.responses[("POST", "/v2/image-to-video")] = {"id": "job-img"}
    provider = make_provider(client=client)
    provider.submit(
        route="video",
        prompt_package={
            "positive_prompt": "The character turns toward camera",
            "asset_bindings": [{"reference_images": ["sha256-ref"]}],
            "resolved_media": [{"reference_id": "sha256-ref", "uri": "https://media.example/ref.png"}],
        },
        idempotency_key="img-job",
    )
    assert client.calls[0][1] == "/v2/image-to-video"
    assert client.calls[0][2]["image_uri"] == "https://media.example/ref.png"


def test_submit_rejects_unresolved_or_non_https_reference():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="resolved_media"):
        provider.submit(
            route="video",
            prompt_package={
                "positive_prompt": "shot",
                "asset_bindings": [{"reference_images": ["missing"]}],
            },
            idempotency_key="k",
        )
    with pytest.raises(ProviderConfigurationError, match="HTTPS"):
        provider.submit(
            route="video",
            prompt_package={
                "positive_prompt": "shot",
                "asset_bindings": [{"reference_images": ["ref"]}],
                "resolved_media": [{"reference_id": "ref", "uri": "http://bad.example/ref.png"}],
            },
            idempotency_key="k",
        )


def test_poll_uses_persisted_endpoint_and_persists_durable_video_asset():
    client = FakeLtxClient()
    persisted = []
    provider = make_provider(client=client, persist=lambda result: persisted.append(result) or {
        "asset_uri": "s3://media/shot-01.mp4", "sha256": "a" * 64,
    })
    client.responses[("GET", "/v2/image-to-video/job-img")] = {
        "status": "completed", "result": {"video_url": "https://cdn.ltx.example/result.mp4", "duration": 8},
    }
    status = provider.poll("image-to-video:job-img")
    assert status.state == "succeeded"
    assert status.output["asset_uri"] == "s3://media/shot-01.mp4"
    assert persisted[0]["provider_job_id"] == "job-img"
    assert client.calls[0][1] == "/v2/image-to-video/job-img"


def test_poll_maps_pending_processing_and_failed_states():
    client = FakeLtxClient()
    provider = make_provider(client=client)
    client.responses[("GET", "/v2/text-to-video/j1")] = {"status": "pending"}
    assert provider.poll("text-to-video:j1").state == "queued"
    client.responses[("GET", "/v2/text-to-video/j1")] = {"status": "processing"}
    assert provider.poll("text-to-video:j1").state == "running"
    client.responses[("GET", "/v2/text-to-video/j1")] = {"status": "failed", "error": {"message": "model error"}}
    result = provider.poll("text-to-video:j1")
    assert result.state == "failed"
    assert "model error" in result.error


def test_ltx_provider_rejects_wrong_route_and_unknown_endpoint_identity():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="video route"):
        provider.submit(route="keyframe", prompt_package={"positive_prompt": "x"}, idempotency_key="k")
    with pytest.raises(ValueError, match="endpoint prefix"):
        provider.poll("job-without-endpoint")



def test_submit_rejects_multiple_references_instead_of_silently_dropping_them():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="exactly one"):
        provider.submit(
            route="video",
            prompt_package={
                "positive_prompt": "shot",
                "asset_bindings": [{"reference_images": ["ref1", "ref2"]}],
                "resolved_media": [
                    {"reference_id": "ref1", "uri": "https://media.example/1.png"},
                    {"reference_id": "ref2", "uri": "https://media.example/2.png"},
                ],
            },
            idempotency_key="k",
        )



def test_same_reference_repeated_across_compiler_fields_is_deduplicated():
    client = FakeLtxClient()
    client.responses[("POST", "/v2/image-to-video")] = {"id": "job-dedup"}
    provider = make_provider(client=client)
    provider.submit(
        route="video",
        prompt_package={
            "positive_prompt": "shot",
            "asset_bindings": [{"reference_images": ["same-ref"]}],
            "task_parameters": {"reference_images": ["same-ref"]},
            "resolved_media": [{"reference_id": "same-ref", "uri": "https://media.example/ref.png"}],
        },
        idempotency_key="dedup",
    )
    assert client.calls[0][1] == "/v2/image-to-video"



def test_ltx_rejects_forged_composite_approval_and_accepts_server_verified_descriptor():
    client = FakeLtxClient()
    client.responses[("POST", "/v2/image-to-video")] = {"id": "approved-job"}
    provider = make_provider(client=client)
    forged = {
        "reference_id": "composite:" + "c" * 64,
        "uri": "https://media.example/composite.png",
        "role": "composite_first_frame",
        "approved": True,
    }
    package = {
        "positive_prompt": "The character turns toward camera",
        "asset_bindings": [{"reference_images": [forged["reference_id"]]}],
        "resolved_media": [forged],
    }
    with pytest.raises(ProviderConfigurationError, match="server-side approval"):
        provider.submit(route="video", prompt_package=package, idempotency_key="forged")

    verified = dict(forged, review_id="review-1", approval_token="opaque-token",
                    project_id="p1", episode_id="e1", shot_id="s1",
                    artifact_sha256="c" * 64, content_sha256="c" * 64)
    provider = LtxVideoProvider(
        model_id="ltx-2-5-fast", client=client,
        output_persister=lambda result: {"asset_uri": "s3://media/out.mp4"},
        first_frame_approval_verifier=lambda descriptor: descriptor.get("approval_token") == "opaque-token",
    )
    package["resolved_media"] = [verified]
    provider.submit(route="video", prompt_package=package, idempotency_key="verified")
    assert client.calls[-1][1] == "/v2/image-to-video"


def test_ltx_uses_server_database_verified_approved_first_frame_binding():
    client = FakeLtxClient()
    client.responses[("POST", "/v2/image-to-video")] = {"id": "approved-first-frame"}
    approved = {
        "tenant_id": "tenant-a", "project_id": "project-a", "episode_id": "episode-a",
        "shot_id": "shot-a", "review_id": "review-a", "reference_id": "composite:" + "c" * 64,
        "uri": "https://media.example/approved.png", "mime_type": "image/png",
        "content_sha256": "c" * 64, "artifact_sha256": "c" * 64,
        "source_reference_ids": ["character", "scene"],
        "source_reference_hashes": ["a" * 64, "b" * 64],
        "role": "composite_first_frame", "approved": True,
        "reviewer_id": "creator", "approved_at": "2026-12-10T00:00:00Z",
    }
    provider = LtxVideoProvider(
        model_id="ltx-2-5-fast", client=client,
        output_persister=lambda result: {"asset_uri": "asset://video/result"},
        first_frame_approval_verifier=lambda descriptor: descriptor == approved,
    )
    provider.submit(route="video", prompt_package={
        "positive_prompt": "The character turns toward camera",
        "approved_first_frame": approved,
    }, idempotency_key="approved-first-frame")
    assert client.calls[0][1] == "/v2/image-to-video"
    assert client.calls[0][2]["image_uri"] == approved["uri"]


def test_ltx_rejects_forged_approved_first_frame_package_binding():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="missing or invalid"):
        provider.submit(route="video", prompt_package={
            "positive_prompt": "shot",
            "approved_first_frame": {"role": "composite_first_frame", "approved": True,
                "uri": "https://attacker.example/frame.png"},
        }, idempotency_key="forged-approved-first-frame")

def test_ltx_uses_server_database_verified_approved_first_frame_binding():
    client = FakeLtxClient()
    client.responses[("POST", "/v2/image-to-video")] = {"id": "approved-first-frame"}
    approved = {
        "tenant_id": "tenant-a", "project_id": "project-a", "episode_id": "episode-a",
        "shot_id": "shot-a", "review_id": "review-a", "reference_id": "composite:" + "c" * 64,
        "uri": "https://media.example/approved.png", "mime_type": "image/png",
        "content_sha256": "c" * 64, "artifact_sha256": "c" * 64,
        "source_reference_ids": ["character", "scene"],
        "source_reference_hashes": ["a" * 64, "b" * 64],
        "role": "composite_first_frame", "approved": True,
        "reviewer_id": "creator", "approved_at": "2026-12-10T00:00:00Z",
    }
    provider = LtxVideoProvider(
        model_id="ltx-2-5-fast", client=client,
        output_persister=lambda result: {"asset_uri": "asset://video/result"},
        first_frame_approval_verifier=lambda descriptor: descriptor == approved,
    )
    provider.submit(route="video", prompt_package={
        "positive_prompt": "The character turns toward camera",
        "approved_first_frame": approved,
    }, idempotency_key="approved-first-frame")
    assert client.calls[0][1] == "/v2/image-to-video"
    assert client.calls[0][2]["image_uri"] == approved["uri"]


def test_ltx_rejects_forged_approved_first_frame_package_binding():
    provider = make_provider()
    with pytest.raises(ProviderConfigurationError, match="missing or invalid"):
        provider.submit(route="video", prompt_package={
            "positive_prompt": "shot",
            "approved_first_frame": {"role": "composite_first_frame", "approved": True,
                "uri": "https://attacker.example/frame.png"},
        }, idempotency_key="forged-approved-first-frame")