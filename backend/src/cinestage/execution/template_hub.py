"""CineStage Template Hub catalog loading and shot-preset application.

Catalog records are inert creative metadata. External workflow graphs are never
executed by this module. Applying a preset only fills unspecified camera fields;
creator-authored shot intent always wins.
"""
from __future__ import annotations

import json
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from cinestage.execution.structured_prompt_compiler import CameraPlan, StructuredShotIntent


class TemplateHubError(ValueError):
    """Template catalog data is malformed or incompatible."""


def load_jsonl_records(raw_jsonl: str) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(raw_jsonl.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise TemplateHubError(f"invalid JSONL at line {line_number}: {exc.msg}") from exc
        if not isinstance(value, dict):
            raise TemplateHubError(f"JSONL line {line_number} must be an object")
        records.append(value)
    return tuple(records)


def validate_template_records(
    records: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    schema: dict[str, Any],
) -> tuple[dict[str, Any], ...]:
    validator = Draft202012Validator(schema)
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for index, record in enumerate(records):
        for error in validator.iter_errors(record):
            path = ".".join(str(part) for part in error.absolute_path)
            errors.append(f"record[{index}] {path}: {error.message}")
        identity = (str(record.get("template_id", "")), str(record.get("version", "")))
        if identity in seen:
            errors.append(f"record[{index}] duplicates template identity {identity[0]}@{identity[1]}")
        seen.add(identity)
    if errors:
        raise TemplateHubError("; ".join(errors))
    return tuple(records)


def load_shot_preset_catalog(raw_json: str) -> tuple[dict[str, Any], ...]:
    try:
        document = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise TemplateHubError(f"invalid shot preset catalog JSON: {exc.msg}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("records"), list):
        raise TemplateHubError("shot preset catalog must contain a records array")
    records = document["records"]
    ids: set[str] = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise TemplateHubError(f"shot preset record[{index}] must be an object")
        template_id = record.get("template_id")
        if not isinstance(template_id, str) or not template_id:
            raise TemplateHubError(f"shot preset record[{index}] has no template_id")
        if template_id in ids:
            raise TemplateHubError(f"duplicate shot preset id: {template_id}")
        ids.add(template_id)
        if not isinstance(record.get("normalized_parameters"), dict):
            raise TemplateHubError(f"shot preset {template_id} has no normalized_parameters")
        if not isinstance(record.get("source_camera_block"), str):
            raise TemplateHubError(f"shot preset {template_id} has no source camera block")
    return tuple(records)


def search_templates(
    records: tuple[dict[str, Any], ...],
    *,
    category: str | None = None,
    tags: tuple[str, ...] = (),
    query: str | None = None,
) -> tuple[dict[str, Any], ...]:
    wanted_tags = set(tags)
    needle = (query or "").casefold()
    matches = []
    for record in records:
        if category and record.get("category") != category:
            continue
        if not wanted_tags.issubset(set(record.get("tags") or [])):
            continue
        haystack = " ".join(
            str(record.get(key, "")) for key in ("template_id", "title", "description")
        ).casefold()
        if needle and needle not in haystack:
            continue
        matches.append(record)
    return tuple(matches)


def apply_shot_preset(
    intent: StructuredShotIntent,
    preset: dict[str, Any],
) -> StructuredShotIntent:
    """Fill missing camera fields from a preset without overriding creator input."""
    params = preset.get("normalized_parameters")
    source_block = preset.get("source_camera_block")
    if not isinstance(params, dict) or not isinstance(source_block, str):
        raise TemplateHubError("preset requires normalized_parameters and source_camera_block")

    current = intent.camera
    lens = params.get("lens_mm")
    aperture = params.get("aperture")
    framing = params.get("shot_size")
    movement = params.get("camera_move")

    updates: dict[str, Any] = {}
    if current.framing is None and isinstance(framing, str):
        updates["framing"] = framing
    if current.movement is None and isinstance(movement, str):
        updates["movement"] = movement.replace("_", " ")
    if current.movement_speed is None and any(
        token in str(movement) for token in ("slow", "push_in", "pull_back", "drift")
    ):
        updates["movement_speed"] = "slow"
    if current.focal_length_mm is None and isinstance(lens, (int, float)):
        updates["focal_length_mm"] = float(lens)
    if current.aperture_f_stop is None and isinstance(aperture, str):
        try:
            updates["aperture_f_stop"] = float(aperture.lower().replace("f/", ""))
        except ValueError:
            pass
    if current.notes is None:
        updates["notes"] = source_block

    camera = current.model_copy(update=updates)
    notes = list(intent.interpretation_notes)
    notes.append(
        f"Camera preset suggestion applied: {preset.get('template_id')}. "
        "Creator-authored camera fields were preserved; review the preset before generation."
    )
    try:
        return intent.model_copy(update={"camera": camera, "interpretation_notes": tuple(notes)})
    except ValidationError as exc:
        raise TemplateHubError(f"could not apply shot preset: {exc}") from exc
