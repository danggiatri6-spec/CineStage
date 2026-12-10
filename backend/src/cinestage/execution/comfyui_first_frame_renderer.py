"""ComfyUI-backed first-frame renderer using an approved image workflow.

The injected executor must submit the graph, wait for a terminal successful ComfyUI
history record, download/persist the actual output, and return its durable descriptor.
This adapter never treats prompt submission as image completion.
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Callable

from .first_frame_composer import CompositeArtifact, FirstFrameRequest
from .workflow_templates import WorkflowTemplate


class ComfyUIFirstFrameRenderer:
    """Adapt a server-approved ComfyUI image workflow to FirstFrameRenderer."""

    def __init__(
        self, *, workflow: WorkflowTemplate, known_node_classes: frozenset[str],
        execute_and_persist: Callable[..., dict[str, Any]],
        resolve_reference: Callable[[dict[str, Any]], str], max_references: int = 8,
    ):
        if workflow.provider_id != "comfyui" or workflow.source_format != "comfyui_api":
            raise ValueError("first-frame renderer requires a ComfyUI API workflow")
        if workflow.task not in {"text_to_image", "image_to_image"}:
            raise ValueError("first-frame workflow must be text-to-image or image-to-image")
        if workflow.unresolved_node_classes:
            raise ValueError("first-frame workflow contains unresolved node classes")
        if not set(workflow.node_classes).issubset(known_node_classes):
            raise ValueError("first-frame workflow contains nodes outside the server allow-list")
        if max_references < 2 or max_references > 32:
            raise ValueError("max_references must be between 2 and 32")
        required_ports = {"composition_instruction", "locked_facts", "forbidden_changes"}
        declared = {port.name for port in workflow.inputs}
        missing = required_ports - declared
        if missing:
            raise ValueError("first-frame workflow lacks required logical inputs: " + ", ".join(sorted(missing)))
        if not required_ports.issubset(workflow.input_bindings):
            raise ValueError("first-frame workflow is missing server-declared node bindings")
        reference_ports = {
            name for name in workflow.input_bindings if name.startswith("reference_")
        }
        try:
            reference_indexes = sorted(int(name.removeprefix("reference_")) for name in reference_ports)
        except ValueError as exc:
            raise ValueError("reference input ports must use reference_<zero-based-index> names") from exc
        if reference_indexes != list(range(len(reference_indexes))) or len(reference_indexes) < 2:
            raise ValueError("first-frame workflow must map contiguous reference_0..reference_N ports")
        self.workflow = workflow
        self.execute_and_persist = execute_and_persist
        self.resolve_reference = resolve_reference
        self.max_references = min(max_references, len(reference_indexes))
        self.renderer_id = "comfyui"
        self.renderer_version = "1"
        self.workflow_version = f"{workflow.workflow_id}:{workflow.version}"

    def render(self, request: FirstFrameRequest) -> CompositeArtifact:
        if len(request.references) > self.max_references:
            raise ValueError("first-frame request exceeds configured reference limit")
        logical: dict[str, Any] = {
            "composition_instruction": request.composition_instruction,
            "locked_facts": "\n".join(request.locked_facts),
            "forbidden_changes": "\n".join(request.forbidden_changes),
        }
        reference_ports = sorted(name for name in self.workflow.input_bindings if name.startswith("reference_"))
        if len(request.references) > len(reference_ports):
            raise ValueError("approved workflow does not declare enough reference input ports")
        for index, reference in enumerate(request.references):
            port = f"reference_{index}"
            if port not in self.workflow.input_bindings:
                raise ValueError(f"approved workflow has no input mapping for {port}")
            resolved = self.resolve_reference({
                "reference_id": reference.reference_id, "asset_id": reference.asset_id,
                "asset_version_id": reference.asset_version_id, "role": reference.role,
                "uri": reference.uri, "content_sha256": reference.content_sha256,
            })
            if not isinstance(resolved, str) or not resolved.strip():
                raise RuntimeError(f"asset resolver returned no ComfyUI image handle for {reference.reference_id}")
            logical[port] = resolved
        graph = copy.deepcopy(self.workflow.graph)
        for name, value in logical.items():
            target = self.workflow.input_bindings.get(name)
            if target is None:
                raise ValueError(f"approved workflow has no server mapping for {name}")
            node_id, input_name = target.split(".", 1)
            graph[node_id]["inputs"][input_name] = value
        # Fingerprint all immutable inputs: retries are idempotent, but revised
        # references or direction must never reuse a stale shot composite.
        fingerprint_payload = {
            "project_id": request.project_id, "episode_id": request.episode_id,
            "shot_id": request.shot_id,
            "references": [
                {"reference_id": item.reference_id, "asset_version_id": item.asset_version_id,
                 "role": item.role, "content_sha256": item.content_sha256}
                for item in request.references
            ],
            "composition_instruction": request.composition_instruction,
            "locked_facts": list(request.locked_facts),
            "forbidden_changes": list(request.forbidden_changes),
            "width": request.width, "height": request.height,
            "workflow_id": self.workflow.workflow_id, "workflow_version": self.workflow.version,
            "workflow_source_sha256": self.workflow.source_sha256,
        }
        fingerprint = hashlib.sha256(
            json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        result = self.execute_and_persist(
            workflow_id=self.workflow.workflow_id, workflow_version=self.workflow.version,
            graph=graph,
            idempotency_key=f"first-frame:{request.project_id}:{request.episode_id}:{request.shot_id}:{fingerprint}",
            expected_width=request.width, expected_height=request.height,\n            source_reference_ids=tuple(item.reference_id for item in request.references),\n            source_reference_hashes=tuple(item.content_sha256 for item in request.references),
        )
        if not isinstance(result, dict):
            raise RuntimeError("ComfyUI executor must return a persisted artifact descriptor")
        required = {"uri", "content_sha256", "mime_type", "width", "height",
                    "source_reference_ids", "source_reference_hashes"}
        missing_result = required - set(result)
        if missing_result:
            raise RuntimeError("ComfyUI executor omitted artifact fields: " + ", ".join(sorted(missing_result)))
        return CompositeArtifact(
            uri=result["uri"], content_sha256=result["content_sha256"],
            mime_type=result["mime_type"], width=result["width"], height=result["height"],
            renderer_id=self.renderer_id, renderer_version=self.renderer_version,
            workflow_version=self.workflow_version,
            source_reference_ids=tuple(result["source_reference_ids"]),
            source_reference_hashes=tuple(result["source_reference_hashes"]),
        )
