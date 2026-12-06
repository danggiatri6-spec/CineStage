"""Structural and cross-field validation for Director Intent v1."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .errors import DirectorIntentSchemaError
from .models import DirectorIntent

_SCHEMA_PATH = Path(__file__).resolve().parents[4] / "schemas" / "director_intent.v1.schema.json"


@dataclass(frozen=True, slots=True)
class ValidationFinding:
    code: str
    message: str
    severity: str = "error"
    path: str = "$"


def _schema() -> dict[str, Any]:
    if not _SCHEMA_PATH.is_file():
        raise RuntimeError(f"Director Intent schema not found: {_SCHEMA_PATH}")
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def _walk(value: Any, path: str = "$"):
    if isinstance(value, dict):
        yield value, path
        for key, child in value.items():
            yield from _walk(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{path}[{index}]")


def _intervals(value: Any, duration: float) -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    for node, path in _walk(value):
        interval = node.get("interval")
        if isinstance(interval, dict) and "start" in interval and "end" in interval:
            start, end = interval["start"], interval["end"]
            if not (0 <= start < end <= duration):
                findings.append(ValidationFinding(
                    "interval.out_of_range",
                    f"Expected 0 <= start < end <= {duration}; got [{start}, {end}).",
                    path=f"{path}.interval",
                ))
        if "time" in node and isinstance(node["time"], (int, float)):
            if not 0 <= node["time"] <= duration:
                findings.append(ValidationFinding(
                    "time.out_of_range", f"Time {node['time']} is outside shot duration {duration}.",
                    path=f"{path}.time",
                ))
    return findings


def _quaternions(value: Any) -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    for node, path in _walk(value):
        if {"x", "y", "z", "w"}.issubset(node):
            components = [node[k] for k in ("x", "y", "z", "w")]
            if all(isinstance(v, (int, float)) for v in components):
                norm = math.sqrt(sum(float(v) ** 2 for v in components))
                if norm < 1e-8 or abs(norm - 1.0) > 1e-3:
                    findings.append(ValidationFinding(
                        "quaternion.not_normalized",
                        f"Quaternion norm must be 1 (tolerance 1e-3); got {norm:.6f}.",
                        path=path,
                    ))
    return findings


def _references(intent: dict[str, Any], actor_ids: set[str]) -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    for section in ("blocking", "performances"):
        for index, item in enumerate(intent.get(section, [])):
            actor = item.get("actor_id")
            if actor not in actor_ids:
                findings.append(ValidationFinding(
                    "actor.unknown_reference", f"{section}[{index}] references unknown actor_id {actor!r}.",
                    path=f"$.{section}[{index}].actor_id",
                ))
    for index, item in enumerate(intent.get("interactions", [])):
        for side in ("source", "target"):
            ref = item.get(side, {})
            actor = ref.get("entity_id") if isinstance(ref, dict) else None
            if actor not in actor_ids:
                findings.append(ValidationFinding(
                    "interaction.unknown_actor",
                    f"interactions[{index}].{side} references unknown actor {actor!r}.",
                    path=f"$.interactions[{index}].{side}.entity_id",
                ))
    camera = intent.get("camera", {})
    for index, item in enumerate(camera.get("screen_direction", [])):
        if item.get("actor_id") not in actor_ids:
            findings.append(ValidationFinding(
                "camera.unknown_actor",
                f"screen_direction[{index}] references unknown actor {item.get('actor_id')!r}.",
                path=f"$.camera.screen_direction[{index}].actor_id",
            ))
    prop_ids = {item.get("prop_id") for item in intent.get("interactions", []) if item.get("prop_id")}
    for node, path in _walk(intent):
        entity_id = node.get("entity_id")
        if entity_id is not None and entity_id not in actor_ids and entity_id not in prop_ids:
            findings.append(ValidationFinding(
                "entity.unknown_reference", f"entity_id {entity_id!r} is neither a participant nor a declared prop.",
                path=f"{path}.entity_id",
            ))
        owner_id = node.get("owner_id")
        if owner_id is not None and owner_id not in actor_ids and owner_id not in prop_ids:
            findings.append(ValidationFinding(
                "anchor.unknown_owner", f"owner_id {owner_id!r} is not a known actor or prop.",
                path=f"{path}.owner_id",
            ))
        actor = node.get("other_actor_id")
        if actor is not None and actor not in actor_ids:
            findings.append(ValidationFinding(
                "actor.unknown_reference", f"other_actor_id {actor!r} is not a participant.",
                path=f"{path}.other_actor_id",
            ))
        participants = node.get("participants")
        if isinstance(participants, list):
            for actor in participants:
                if actor not in actor_ids:
                    findings.append(ValidationFinding(
                        "actor.unknown_reference", f"Constraint participant {actor!r} is not a participant.",
                        path=f"{path}.participants",
                    ))
    for index, item in enumerate(intent.get("beats", [])):
        initiator = item.get("initiator")
        if initiator is not None and initiator not in actor_ids:
            findings.append(ValidationFinding(
                "beat.unknown_initiator", f"Beat initiator {initiator!r} is not a participant.",
                path=f"$.beats[{index}].initiator",
            ))
    return findings


def _handoffs(intent: dict[str, Any]) -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    by_prop: dict[str, list[tuple[float, float, float, str]]] = {}
    for index, item in enumerate(intent.get("interactions", [])):
        if item.get("type") != "handoff":
            continue
        interval = item.get("interval", {})
        prop_id = item.get("prop_id")
        transfer = item.get("transfer_complete_at")
        if not prop_id or transfer is None:
            findings.append(ValidationFinding(
                "handoff.missing_transfer_data",
                "Handoff requires prop_id and transfer_complete_at for ownership transition.",
                path=f"$.interactions[{index}]",
            ))
            continue
        start, end = interval.get("start"), interval.get("end")
        if start is None or end is None or not start <= transfer <= end:
            findings.append(ValidationFinding(
                "handoff.transfer_outside_interval",
                "transfer_complete_at must lie within the handoff interval.",
                path=f"$.interactions[{index}].transfer_complete_at",
            ))
            continue
        source = item.get("source", {}).get("entity_id", "")
        target = item.get("target", {}).get("entity_id", "")
        by_prop.setdefault(prop_id, []).append((start, end, transfer, f"{source}->{target}"))
    for prop_id, events in by_prop.items():
        events.sort(key=lambda event: event[2])
        previous_target: str | None = None
        previous_transfer: float | None = None
        for start, end, transfer, edge in events:
            source, target = edge.split("->", 1)
            if previous_transfer is not None and start < previous_transfer:
                findings.append(ValidationFinding(
                    "handoff.overlapping_ownership_transition",
                    f"Prop {prop_id!r} has overlapping handoffs; ownership cannot be transferred twice concurrently.",
                    path="$.interactions",
                ))
            if previous_target is not None and source != previous_target:
                findings.append(ValidationFinding(
                    "handoff.owner_chain_discontinuity",
                    f"Prop {prop_id!r} was last transferred to {previous_target!r}, but the next handoff source is {source!r}.",
                    path="$.interactions",
                ))
            previous_target, previous_transfer = target, transfer
    return findings


def validate_director_intent(data: dict[str, Any] | DirectorIntent) -> list[ValidationFinding]:
    """Validate schema plus semantics; never upgrades declared status to validated."""
    raw = data.model_dump(mode="json", exclude_none=True) if isinstance(data, DirectorIntent) else data
    validator = Draft202012Validator(_schema(), format_checker=FormatChecker())
    schema_errors = sorted(validator.iter_errors(raw), key=lambda error: list(map(str, error.absolute_path)))
    if schema_errors:
        first = schema_errors[0]
        location = "$" + "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in first.absolute_path)
        raise DirectorIntentSchemaError(f"{location}: {first.message}")

    actor_ids = [item["actor_id"] for item in raw["participants"]]
    findings: list[ValidationFinding] = []
    if len(actor_ids) != len(set(actor_ids)):
        findings.append(ValidationFinding("actor.duplicate_id", "participants.actor_id values must be unique."))
    actor_set = set(actor_ids)
    findings.extend(_intervals(raw, raw["timebase"]["duration"]))
    findings.extend(_quaternions(raw))
    findings.extend(_references(raw, actor_set))
    findings.extend(_handoffs(raw))
    return findings
