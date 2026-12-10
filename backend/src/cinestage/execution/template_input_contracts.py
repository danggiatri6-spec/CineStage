"""Compile catalog template inputs into typed, fail-closed contracts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from cinestage.assets.bible import AssetKind


MEDIA_KINDS = frozenset({"image", "image_asset", "image_set", "video", "audio"})
SCALAR_KINDS = frozenset({
    "seconds", "observable_action", "actor_or_point", "timed_action",
    "constraints", "enum", "path", "text", "story_intent", "stable_id",
    "document", "visual_contract", "asset_manifest", "action_timeline", "audio_metadata",\n    "camera_contract", "capability_manifest", "continuity_context", "file",\n    "integer_or_null", "manifest", "provider_metadata", "script_line",\n    "sound_plan", "spatial_layout", "spatial_pose", "structured_shot",\n    "versioned_reference",
})


@dataclass(frozen=True, slots=True)
class TemplateInputContract:
    name: str
    kind: str
    required: bool
    media: bool
    allow_multiple: bool
    expected_asset_kind: AssetKind | None


def compile_template_input_contracts(
    templates: Iterable[dict[str, Any]],
) -> tuple[TemplateInputContract, ...]:
    """Merge compatible declarations while preserving the strongest constraints."""
    contracts: dict[str, TemplateInputContract] = {}
    for template in templates:
        template_id = template.get("template_id", "<unknown>")
        inputs = template.get("inputs", ())
        if not isinstance(inputs, (list, tuple)):
            raise ValueError(f"template {template_id!r} inputs must be a list")
        for item in inputs:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise ValueError(f"template {template_id!r} has an invalid input declaration")
            name, kind = item["name"], item.get("kind")
            if not name.strip() or not isinstance(kind, str) or not kind.strip():
                raise ValueError(f"template {template_id!r} input requires name and kind")
            if kind not in MEDIA_KINDS and kind not in SCALAR_KINDS:
                raise ValueError(f"unsupported input kind {kind!r} for {name!r}")
            media = kind in MEDIA_KINDS
            asset_kind_value = item.get("asset_kind")
            try:
                expected_kind = AssetKind(asset_kind_value) if asset_kind_value else None
            except ValueError as exc:
                raise ValueError(f"invalid asset_kind {asset_kind_value!r} for {name!r}") from exc
            if expected_kind is not None and not media:
                raise ValueError(f"non-media input {name!r} cannot declare asset_kind")
            contract = TemplateInputContract(
                name=name, kind=kind, required=item.get("required", False) is True,
                media=media, allow_multiple=kind == "image_set",
                expected_asset_kind=expected_kind,
            )
            previous = contracts.get(name)
            if previous is None:
                contracts[name] = contract
                continue
            if previous.kind != contract.kind:
                raise ValueError(
                    f"conflicting declarations for input {name!r}: "
                    f"{previous.kind!r} versus {contract.kind!r}"
                )
            if (
                previous.expected_asset_kind is not None
                and contract.expected_asset_kind is not None
                and previous.expected_asset_kind != contract.expected_asset_kind
            ):
                raise ValueError(
                    f"conflicting asset kinds for input {name!r}: "
                    f"{previous.expected_asset_kind.value!r} versus "
                    f"{contract.expected_asset_kind.value!r}"
                )
            contracts[name] = TemplateInputContract(
                name=name, kind=kind,
                required=previous.required or contract.required,
                media=media,
                allow_multiple=previous.allow_multiple and contract.allow_multiple,
                expected_asset_kind=previous.expected_asset_kind or contract.expected_asset_kind,
            )
    return tuple(contracts[name] for name in sorted(contracts))
