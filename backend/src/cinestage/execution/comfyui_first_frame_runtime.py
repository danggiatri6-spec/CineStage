"""Concrete synchronous ComfyUI runtime for review-gated first-frame composition.

Reference loading and durable asset persistence are injected storage boundaries; ComfyUI
upload, queue submission, history polling and output download are implemented here.
"""
from __future__ import annotations

import hashlib
import json
import struct
import time
import uuid
from typing import Any, Callable

from .comfyui_provider import UrllibComfyUIClient, MAX_UPLOAD_BYTES
from .workflow_templates import WorkflowTemplate


class ComfyUIFirstFrameRuntime:
    def __init__(
        self, *, client: UrllibComfyUIClient, workflow: WorkflowTemplate,
        reference_loader: Callable[[dict[str, Any]], bytes],
        output_persister: Callable[[bytes, dict[str, Any]], dict[str, Any]],
        poll_interval_seconds: float = 2.0, timeout_seconds: float = 600.0,
    ):
        if workflow.provider_id != "comfyui" or workflow.source_format != "comfyui_api":
            raise ValueError("runtime requires a ComfyUI API workflow")
        if workflow.task not in {"text_to_image", "image_to_image"}:
            raise ValueError("runtime requires an image generation workflow")
        if poll_interval_seconds <= 0 or timeout_seconds <= 0:
            raise ValueError("poll interval and timeout must be positive")
        self.client = client
        self.workflow = workflow
        self.reference_loader = reference_loader
        self.output_persister = output_persister
        self.poll_interval_seconds = poll_interval_seconds
        self.timeout_seconds = timeout_seconds

    def resolve_reference(self, reference: dict[str, Any]) -> str:
        content = self.reference_loader(reference)
        if not isinstance(content, bytes) or not content or len(content) > MAX_UPLOAD_BYTES:
            raise RuntimeError("reference loader must return bounded, non-empty image bytes")
        digest = hashlib.sha256(content).hexdigest()
        if digest != reference.get("content_sha256"):
            raise RuntimeError("reference asset content hash does not match the pinned version")
        mime = self._image_mime(content)
        filename = f"cs-{digest[:32]}.{ {'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[mime] }"
        return self.client.upload_image(content, filename=filename, mime_type=mime, subfolder="cinestage/references")

    @staticmethod
    def _image_mime(content: bytes) -> str:
        if content.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
            return "image/png"
        if content.startswith(b"\\xff\\xd8\\xff"):
            return "image/jpeg"
        if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            return "image/webp"
        raise RuntimeError("reference bytes are not a supported PNG, JPEG or WebP image")

    @staticmethod
    def _png_dimensions(content: bytes) -> tuple[int, int]:
        if len(content) < 24 or not content.startswith(b"\\x89PNG\\r\\n\\x1a\\n") or content[12:16] != b"IHDR":
            raise RuntimeError("ComfyUI first-frame output must be a valid PNG image")
        return struct.unpack(">II", content[16:24])

    def execute_and_persist(
        self, *, workflow_id: str, workflow_version: int, graph: dict[str, Any],
        idempotency_key: str, expected_width: int, expected_height: int,
        source_reference_ids: tuple[str, ...], source_reference_hashes: tuple[str, ...],
    ) -> dict[str, Any]:
        if workflow_id != self.workflow.workflow_id or workflow_version != self.workflow.version:
            raise ValueError("runtime workflow identity/version mismatch")
        client_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "cinestage:" + idempotency_key))
        submitted = self.client.request_json("POST", "/prompt", body={
            "prompt": graph, "client_id": client_id,
            "extra_data": {"cinestage_workflow_id": workflow_id, "cinestage_workflow_version": workflow_version},
        })
        prompt_id = submitted.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise RuntimeError("ComfyUI submit response omitted prompt_id")
        deadline = time.monotonic() + self.timeout_seconds
        record = None
        while time.monotonic() < deadline:
            history = self.client.request_json("GET", "/history/" + __import__("urllib.parse").parse.quote(prompt_id, safe=""))
            candidate = history.get(prompt_id)
            if isinstance(candidate, dict):
                status = candidate.get("status") or {}
                if isinstance(status, dict) and status.get("status_str") in {"error", "failed"}:
                    raise RuntimeError("ComfyUI first-frame generation failed: " + json.dumps(status, ensure_ascii=False)[:2000])
                if isinstance(status, dict) and status.get("completed") is True:
                    record = candidate
                    break
            time.sleep(self.poll_interval_seconds)
        if record is None:
            raise TimeoutError(f"ComfyUI first-frame generation timed out: {prompt_id}")
        outputs = record.get("outputs")
        if not isinstance(outputs, dict):
            raise RuntimeError("ComfyUI completed without an output object")
        images = [item for node in outputs.values() if isinstance(node, dict)
                  for item in node.get("images", []) if isinstance(item, dict)]
        if len(images) != 1:
            raise RuntimeError(f"first-frame workflow must produce exactly one image; received {len(images)}")
        output = images[0]
        filename, subfolder, image_type = output.get("filename"), output.get("subfolder", ""), output.get("type", "output")
        if not isinstance(filename, str) or not filename:
            raise RuntimeError("ComfyUI output image omitted filename")
        content = self.client.download_image(filename=filename, subfolder=subfolder, image_type=image_type)
        width, height = self._png_dimensions(content)
        if (width, height) != (expected_width, expected_height):
            raise RuntimeError("ComfyUI output dimensions do not match requested first-frame canvas")
        digest = hashlib.sha256(content).hexdigest()
        descriptor = self.output_persister(content, {
            "content_sha256": digest, "mime_type": "image/png", "width": width, "height": height,
            "provider_id": "comfyui", "workflow_id": workflow_id, "workflow_version": workflow_version,
            "provider_job_id": prompt_id, "idempotency_key": idempotency_key,
            "source_reference_ids": list(source_reference_ids),
            "source_reference_hashes": list(source_reference_hashes),
        })
        if not isinstance(descriptor, dict) or not isinstance(descriptor.get("uri"), str):
            raise RuntimeError("first-frame output persister must return a durable HTTPS uri")
        if descriptor.get("content_sha256") != digest:
            raise RuntimeError("persisted first-frame hash does not match generated bytes")
        return {
            **descriptor, "content_sha256": digest, "mime_type": "image/png",
            "width": width, "height": height,
            "source_reference_ids": list(source_reference_ids),
            "source_reference_hashes": list(source_reference_hashes),
        }
