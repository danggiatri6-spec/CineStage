"""Safe import boundary and metadata extraction for external ComfyUI workflows.

Graphs remain inert JSON. This module extracts reviewable dependency and prompt
metadata; it never imports custom nodes, downloads models, evaluates expressions,
or executes a workflow.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DependencyType = Literal["custom_node", "checkpoint", "lora", "vae", "controlnet", "clip", "unet", "other"]
PromptPolarity = Literal["positive", "negative", "unknown"]


class WorkflowDependency(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dependency_type: DependencyType
    name: str = Field(min_length=1)
    required: bool = True
    node_ids: tuple[str, ...] = ()
    notes: str | None = None


class WorkflowPort(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(min_length=1)
    data_type: str = "unknown"
    required: bool = False
    description: str | None = None


class WorkflowPromptField(BaseModel):
    """Text found on a prompt-encoding node; polarity is conservative."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    node_id: str = Field(min_length=1)
    node_class: str = Field(min_length=1)
    input_name: str = Field(min_length=1)
    polarity: PromptPolarity = "unknown"
    text: str = Field(min_length=1)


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
    prompt_fields: tuple[WorkflowPromptField, ...] = ()
    parameter_schema: dict[str, Any] = Field(default_factory=dict)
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
        return self


class WorkflowImportError(ValueError):
    """External workflow data is malformed or outside safe import limits."""


_MODEL_KEY_TYPES = {
    "ckpt_name": "checkpoint",
    "checkpoint": "checkpoint",
    "lora_name": "lora",
    "vae_name": "vae",
    "control_net_name": "controlnet",
    "controlnet_name": "controlnet",
    "clip_name": "clip",
    "unet_name": "unet",
}


def _node_records(document: dict[str, Any], source_format: str) -> list[tuple[str, dict[str, Any], str]]:
    records: list[tuple[str, dict[str, Any], str]] = []
    if source_format == "comfyui_api":
        if "nodes" in document and isinstance(document["nodes"], list):
            raise WorkflowImportError("UI-format nodes list requires source_format='comfyui_ui'")
        for node_id, node in document.items():
            if not isinstance(node, dict):
                raise WorkflowImportError(f"node {node_id!r} must be an object")
            class_name = node.get("class_type")
            if not isinstance(class_name, str) or not class_name.strip():
                raise WorkflowImportError(f"node {node_id!r} has no valid class_type")
            if not isinstance(node.get("inputs", {}), dict):
                raise WorkflowImportError(f"node {node_id!r} inputs must be an object")
            records.append((str(node_id), node, class_name))
        return records

    raw_nodes = document.get("nodes")
    if not isinstance(raw_nodes, list):
        raise WorkflowImportError("ComfyUI UI workflow must contain a nodes list")
    for index, node in enumerate(raw_nodes):
        if not isinstance(node, dict):
            raise WorkflowImportError(f"nodes[{index}] must be an object")
        class_name = node.get("type")
        if not isinstance(class_name, str) or not class_name.strip():
            raise WorkflowImportError(f"nodes[{index}] has no valid type")
        records.append((str(node.get("id", index)), node, class_name))
    return records


def _dependency_type(class_name: str, input_name: str) -> str | None:
    key = input_name.casefold()
    if key in _MODEL_KEY_TYPES:
        return _MODEL_KEY_TYPES[key]
    cls = class_name.casefold()
    if "loraloader" in cls:
        return "lora"
    if "checkpointloader" in cls:
        return "checkpoint"
    if "vaeloader" in cls:
        return "vae"
    if "controlnetloader" in cls:
        return "controlnet"
    if "cliploader" in cls:
        return "clip"
    if "unetloader" in cls:
        return "unet"
    return None


def _extract_dependencies(records: list[tuple[str, dict[str, Any], str]],
                          unresolved: tuple[str, ...]) -> tuple[WorkflowDependency, ...]:
    grouped: dict[tuple[str, str], set[str]] = {}
    for node_id, node, class_name in records:
        inputs = node.get("inputs", {})
        candidates: list[tuple[str, Any]] = []
        if isinstance(inputs, dict):
            candidates.extend((str(key), value) for key, value in inputs.items())
        # ComfyUI UI exports commonly store loader/model widget values outside
        # the graph input links. Named widgets are safer than positional guesses.
        named = node.get("widgets_values_named", {})
        if isinstance(named, dict):
            candidates.extend((str(key), value) for key, value in named.items())
        for key, value in candidates:
            kind = _dependency_type(class_name, key)
            if kind and isinstance(value, str) and value.strip():
                grouped.setdefault((kind, value.strip()), set()).add(node_id)
    result = [
        WorkflowDependency(dependency_type=kind, name=name, node_ids=tuple(sorted(node_ids)),
                           notes="Extracted from a named workflow input; verify file availability locally.")
        for (kind, name), node_ids in sorted(grouped.items())
    ]
    for class_name in unresolved:
        result.append(WorkflowDependency(
            dependency_type="custom_node", name=class_name,
            notes="Node class is not in the supplied known-node catalogue; review before execution.",
        ))
    return tuple(result)


def _extract_prompt_fields(records: list[tuple[str, dict[str, Any], str]]) -> tuple[WorkflowPromptField, ...]:
    fields: list[WorkflowPromptField] = []
    for node_id, node, class_name in records:
        cls = class_name.casefold()
        if not any(token in cls for token in ("cliptextencode", "textencode", "promptencode",
                                      "image2video", "imagetovideo", "text2video",
                                      "texttovideo", "reference")):
            continue
        meta = node.get("_meta") or {}
        title = str(meta.get("title", node.get("title", ""))).casefold() if isinstance(meta, dict) else ""
        inputs = node.get("inputs", {})
        candidates: list[tuple[str, str]] = []
        if isinstance(inputs, dict):
            for key, value in inputs.items():
                if isinstance(value, str) and value.strip() and key.casefold() in {"text", "prompt", "positive", "negative"}:
                    candidates.append((str(key), value.strip()))
        named = node.get("widgets_values_named", {})
        if isinstance(named, dict):
            for key, value in named.items():
                normalized = str(key).casefold()
                if isinstance(value, str) and value.strip() and (
                    normalized in {"text", "prompt", "positive", "negative"}
                    or normalized.endswith(".prompt")
                    or normalized.endswith(".positive")
                    or normalized.endswith(".negative")
                ):
                    candidates.append((str(key), value.strip()))
        # Some provider nodes (for example LTX API nodes) expose their prompt
        # only in positional widgets. Keep such values explicitly unknown;
        # never infer polarity or silently treat arbitrary note text as prompt.
        if not candidates and any(token in cls for token in ("cliptextencode", "textencode", "promptencode",
                                                          "image2video", "imagetovideo",
                                                          "text2video", "texttovideo", "reference")):
            widgets = node.get("widgets_values")
            if isinstance(widgets, list):
                text_encoder = any(token in cls for token in ("cliptextencode", "textencode", "promptencode"))
                minimum_length = 1 if text_encoder else 40
                for index, value in enumerate(widgets):
                    if isinstance(value, str) and value.strip() and len(value.strip()) >= minimum_length:
                        candidates.append((f"widgets_values[{index}]", value.strip()))
        for input_name, value in candidates:
            cue = f"{title} {input_name}".casefold()
            polarity: PromptPolarity = "negative" if re.search(r"negative|uncond", cue) else (
                "positive" if re.search(r"positive|cond", cue) else "unknown"
            )
            fields.append(WorkflowPromptField(
                node_id=node_id, node_class=class_name, input_name=input_name,
                polarity=polarity, text=value,
            ))
    return tuple(fields)


def import_comfyui_workflow(
    raw_json: str,
    *,
    workflow_id: str,
    name: str,
    version: int = 1,
    source_format: Literal["comfyui_api", "comfyui_ui"] = "comfyui_api",
    known_node_classes: frozenset[str] = frozenset(),
    max_bytes: int = 20_000_000,
    max_nodes: int = 5_000,
) -> WorkflowTemplate:
    """Parse a ComfyUI graph as inert JSON and extract reviewable metadata."""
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

    records = _node_records(document, source_format)
    if len(records) > max_nodes:
        raise WorkflowImportError("workflow exceeds the configured node-count limit")
    classes = tuple(sorted({class_name for _, _, class_name in records}))
    unresolved = tuple(class_name for class_name in classes if class_name not in known_node_classes)
    dependencies = _extract_dependencies(records, unresolved)
    prompt_fields = _extract_prompt_fields(records)
    return WorkflowTemplate(
        workflow_id=workflow_id,
        version=version,
        source_format=source_format,
        name=name,
        graph=document,
        dependencies=dependencies,
        prompt_fields=prompt_fields,
        source_sha256=hashlib.sha256(encoded).hexdigest(),
        node_classes=classes,
        unresolved_node_classes=unresolved,
    )
