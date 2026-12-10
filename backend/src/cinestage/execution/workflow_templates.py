"""Safe import boundary for external ComfyUI workflow JSON.

Imported graphs are parsed as data only. This module never imports custom nodes,
downloads model files, evaluates expressions, or executes workflow code.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class WorkflowDependency(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dependency_type: Literal["custom_node", "checkpoint", "lora", "vae", "controlnet", "other"]
    name: str = Field(min_length=1)
    required: bool = True
    notes: str | None = None


class WorkflowPort(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(min_length=1)
    data_type: str = "unknown"
    required: bool = False
    description: str | None = None


class WorkflowTemplate(BaseModel):
    """Portable metadata around a preserved source graph; not an executable job."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    workflow_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    source_format: Literal["comfyui_api", "comfyui_ui"] = "comfyui_api"
    provider_id: str = "comfyui"
    name: str = Field(min_length=1)
    description: str = ""
    task: Literal["text_to_image", "image_to_image", "text_to_video", "image_to_video", "video_to_video", "unknown"] = "unknown"
    graph: dict[str, Any]
    inputs: tuple[WorkflowPort, ...] = ()
    outputs: tuple[WorkflowPort, ...] = ()
    dependencies: tuple[WorkflowDependency, ...] = ()
    parameter_schema: dict[str, Any] = Field(default_factory=dict)
    input_bindings: dict[str, str] = Field(default_factory=dict)
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    node_classes: tuple[str, ...] = ()
    unresolved_node_classes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_ports_and_nodes(self):
        input_names = [port.name for port in self.inputs]
        output_names = [port.name for port in self.outputs]
        if len(input_names) != len(set(input_names)):
            raise ValueError("workflow input port names must be unique")
        if len(output_names) != len(set(output_names)):
            raise ValueError("workflow output port names must be unique")
        if len(self.node_classes) != len(set(self.node_classes)):
            raise ValueError("node_classes must be unique")
        if not set(self.unresolved_node_classes).issubset(set(self.node_classes)):
            raise ValueError("unresolved node classes must exist in node_classes")
        if set(self.input_bindings) - set(input_names):
            raise ValueError("input_bindings must reference declared workflow input ports")
        if self.source_format == "comfyui_api":
            for port_name, target in self.input_bindings.items():
                if not isinstance(target, str) or "." not in target:
                    raise ValueError(f"input binding for {port_name} must use '<node_id>.<input_name>'")
                node_id, input_name = target.split(".", 1)
                node = self.graph.get(node_id)
                if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict) or input_name not in node["inputs"]:
                    raise ValueError(f"input binding for {port_name} targets an unknown node input")
        return self


class WorkflowImportError(ValueError):
    """External workflow data is malformed or outside safe import limits."""


def import_comfyui_workflow(
    raw_json: str,
    *,
    workflow_id: str,
    name: str,
    version: int = 1,
    source_format: Literal["comfyui_api", "comfyui_ui"] = "comfyui_api",
    task: Literal["text_to_image", "image_to_image", "text_to_video", "image_to_video", "video_to_video", "unknown"] = "unknown",
    known_node_classes: frozenset[str] = frozenset(),
    inputs: tuple[WorkflowPort, ...] = (),
    outputs: tuple[WorkflowPort, ...] = (),
    input_bindings: dict[str, str] | None = None,
    parameter_schema: dict[str, Any] | None = None,
    max_bytes: int = 20_000_000,
    max_nodes: int = 5_000,
) -> WorkflowTemplate:
    """Parse a ComfyUI graph as inert JSON and report unresolved custom nodes."""
    if not isinstance(raw_json, str) or not raw_json.strip():
        raise WorkflowImportError("workflow JSON must be a non-empty string")
    encoded = raw_json.encode("utf-8")
    if len(encoded) > max_bytes:
        raise WorkflowImportError("workflow JSON exceeds the configured import size limit")
    try:
        document = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise WorkflowImportError(f"invalid workflow JSON: {exc.msg}") from exc
    if not isinstance(document, dict):
        raise WorkflowImportError("workflow root must be a JSON object")

    # ComfyUI API exports use node-id -> {class_type, inputs}; UI exports use
    # nodes: [{type, ...}]. Preserve the original graph without executing it.
    if source_format == "comfyui_api":
        raw_nodes = document
        if "nodes" in document and isinstance(document["nodes"], list):
            raise WorkflowImportError("UI-format nodes list requires source_format='comfyui_ui'")
        node_records = []
        for node_id, node in raw_nodes.items():
            if not isinstance(node, dict):
                raise WorkflowImportError(f"node {node_id!r} must be an object")
            class_name = node.get("class_type")
            if not isinstance(class_name, str) or not class_name.strip():
                raise WorkflowImportError(f"node {node_id!r} has no valid class_type")
            if not isinstance(node.get("inputs", {}), dict):
                raise WorkflowImportError(f"node {node_id!r} inputs must be an object")
            node_records.append(class_name)
    else:
        raw_nodes = document.get("nodes")
        if not isinstance(raw_nodes, list):
            raise WorkflowImportError("ComfyUI UI workflow must contain a nodes list")
        node_records = []
        for index, node in enumerate(raw_nodes):
            if not isinstance(node, dict):
                raise WorkflowImportError(f"nodes[{index}] must be an object")
            class_name = node.get("type")
            if not isinstance(class_name, str) or not class_name.strip():
                raise WorkflowImportError(f"nodes[{index}] has no valid type")
            node_records.append(class_name)

    if len(node_records) > max_nodes:
        raise WorkflowImportError("workflow exceeds the configured node-count limit")
    classes = tuple(sorted(set(node_records)))
    unresolved = tuple(name for name in classes if name not in known_node_classes)
    dependencies = tuple(
        WorkflowDependency(
            dependency_type="custom_node",
            name=class_name,
            required=True,
            notes="Node class not present in the local known-node catalogue; review before execution.",
        )
        for class_name in unresolved
    )
    return WorkflowTemplate(
        workflow_id=workflow_id,
        version=version,
        source_format=source_format,
        task=task,
        name=name,
        graph=document,
        dependencies=dependencies,
        inputs=inputs,
        outputs=outputs,
        input_bindings=input_bindings or {},
        parameter_schema=parameter_schema or {},
        source_sha256=hashlib.sha256(encoded).hexdigest(),
        node_classes=classes,
        unresolved_node_classes=unresolved,
    )
