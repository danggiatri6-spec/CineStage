"""Bind template inputs to approved, versioned Asset Bible references.

Fail-closed adapter: available input names are produced only after resolving
approved active-version references with SHA-256 and provider media URI. Textual
inputs require an explicit creator decision.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urlparse

from cinestage.assets.bible import AssetBible, AssetKind


@dataclass(frozen=True, slots=True)
class TemplateAssetInput:
    input_name: str
    entity_id: str
    reference_id: str
    expected_kind: AssetKind


@dataclass(frozen=True, slots=True)
class BoundTemplateAsset:
    input_name: str
    asset_id: str
    entity_id: str
    asset_version_id: str
    reference_id: str
    content_sha256: str
    provider_uri: str
    asset_kind: str


@dataclass(frozen=True, slots=True)
class TemplateInputBindingResult:
    ready: bool
    available_inputs: tuple[str, ...]
    missing_inputs: tuple[str, ...]
    bound_assets: tuple[BoundTemplateAsset, ...]
    creator_decisions: tuple[tuple[str, str], ...]


def bind_template_inputs(
    bible: AssetBible,
    *,
    required_input_names: tuple[str, ...],
    asset_bindings: tuple[TemplateAssetInput, ...] = (),
    media_uri_by_reference_id: Mapping[str, str],
    creator_decisions: Mapping[str, str] | None = None,
) -> TemplateInputBindingResult:
    """Resolve inputs from approved active assets or explicit creator decisions.

    expected_kind is explicit to prevent guessing whether a reference is a
    character, scene, wardrobe or prop. Media URIs must come from the configured
    ProviderMediaResolver; only HTTPS URLs are accepted.
    """
    if not isinstance(bible, AssetBible):
        raise TypeError("bible must be an AssetBible")
    required = tuple(required_input_names)
    if any(not isinstance(name, str) or not name.strip() for name in required):
        raise ValueError("required input names must be non-empty strings")
    if len(required) != len(set(required)):
        raise ValueError("required input names must be unique")
    if not isinstance(media_uri_by_reference_id, Mapping):
        raise TypeError("media_uri_by_reference_id must be a mapping")

    bindings_by_name: dict[str, TemplateAssetInput] = {}
    for binding in asset_bindings:
        if binding.input_name in bindings_by_name:
            raise ValueError(f"duplicate asset binding for input {binding.input_name!r}")
        if binding.input_name not in required:
            raise ValueError(f"asset binding references undeclared input {binding.input_name!r}")
        bindings_by_name[binding.input_name] = binding

    decisions = dict(creator_decisions or {})
    if set(decisions) - set(required):
        raise ValueError("creator decisions contain undeclared input names")
    if set(decisions) & set(bindings_by_name):
        raise ValueError("an input cannot be satisfied by both an asset and a creator decision")

    assets_by_entity = {asset.entity_id: asset for asset in bible.assets}
    resolved: list[BoundTemplateAsset] = []
    available: list[str] = []
    missing: list[str] = []
    used_asset_ids: set[str] = set()
    used_reference_ids: set[str] = set()

    for input_name in required:
        binding = bindings_by_name.get(input_name)
        if binding is None:
            decision = decisions.get(input_name)
            if isinstance(decision, str) and decision.strip():
                available.append(input_name)
            else:
                missing.append(input_name)
            continue

        asset = assets_by_entity.get(binding.entity_id)
        if asset is None:
            raise ValueError(f"asset entity {binding.entity_id!r} does not exist in Asset Bible")
        if asset.kind != binding.expected_kind:
            raise ValueError(f"asset {binding.entity_id!r} has kind {asset.kind.value}, not {binding.expected_kind.value}")
        version = asset.active_version
        if version is None or not version.approved:
            raise ValueError(f"asset {binding.entity_id!r} has no approved active version")
        if asset.locks.continuity and not version.locked:
            raise ValueError(f"asset {binding.entity_id!r} is continuity-locked but active version is not locked")
        matches = [
            ref for ref in version.reference_images
            if ref.reference_id == binding.reference_id
            and ref.asset_version_id == version.version_id
            and ref.approved
        ]
        if len(matches) != 1:
            raise ValueError(f"reference {binding.reference_id!r} is not approved on active version {version.version_id!r}")
        reference = matches[0]
        # reference_id is an opaque stable identifier; the digest is a separate
        # integrity field and must not be assumed to equal that identifier.
        import re
        if not isinstance(reference.content_sha256, str) or re.fullmatch(r"[a-f0-9]{64}", reference.content_sha256) is None:
            raise ValueError(f"reference {reference.reference_id!r} has no valid content SHA-256")
        uri = media_uri_by_reference_id.get(reference.reference_id)
        if not isinstance(uri, str) or not uri.strip():
            raise ValueError(f"reference {reference.reference_id!r} has no resolved provider media URI")
        parsed = urlparse(uri)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("provider media URIs must be HTTPS URLs without embedded credentials")
        if asset.asset_id in used_asset_ids:
            raise ValueError(f"asset {asset.asset_id!r} is bound to more than one template input")
        if reference.reference_id in used_reference_ids:
            raise ValueError(f"reference {reference.reference_id!r} is bound more than once")
        used_asset_ids.add(asset.asset_id)
        used_reference_ids.add(reference.reference_id)
        resolved.append(BoundTemplateAsset(
            input_name=input_name, asset_id=asset.asset_id, entity_id=asset.entity_id,
            asset_version_id=version.version_id, reference_id=reference.reference_id,
            content_sha256=reference.content_sha256, provider_uri=uri,
            asset_kind=asset.kind.value,
        ))
        available.append(input_name)

    return TemplateInputBindingResult(
        ready=not missing, available_inputs=tuple(available),
        missing_inputs=tuple(missing), bound_assets=tuple(resolved),
        creator_decisions=tuple(sorted(
            (name, value.strip()) for name, value in decisions.items()
            if isinstance(value, str) and value.strip()
        )),
    )
