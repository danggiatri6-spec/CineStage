"""Resolve AI-video character references only from authoritative project assets.

No URL, checksum, actor identity, or visual reference is inferred. Callers pass
asset records read from the project's asset catalogue and explicitly select an
asset when an actor has multiple approved visual versions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping

from .control_manifest import ReferenceAsset


@dataclass(frozen=True, slots=True)
class CharacterVisualAsset:
    asset_id: str
    actor_id: str
    content_sha256: str
    uri: str
    version_id: str


def build_character_references(
    actor_ids: Iterable[str],
    assets: Iterable[CharacterVisualAsset],
    *,
    selected_asset_by_actor: Mapping[str, str] | None = None,
) -> tuple[ReferenceAsset, ...]:
    """Return one pinned character reference per actor, failing on ambiguity.

    Asset records must come from the project's authoritative asset catalogue.
    Selection is explicit if there is more than one asset for an actor. Assets
    belonging to another actor, malformed hashes, empty URIs, duplicate IDs,
    and missing selections are rejected.
    """
    requested = tuple(actor_ids)
    if any(not isinstance(actor_id, str) or not actor_id.strip() for actor_id in requested):
        raise ValueError("actor IDs must be non-empty strings")
    if len(requested) != len(set(requested)):
        raise ValueError("actor IDs must be unique")

    by_actor: dict[str, list[CharacterVisualAsset]] = {}
    seen_asset_ids: set[str] = set()
    for asset in assets:
        if asset.asset_id in seen_asset_ids:
            raise ValueError(f"duplicate character asset ID: {asset.asset_id}")
        seen_asset_ids.add(asset.asset_id)
        if not asset.actor_id.strip():
            raise ValueError(f"asset {asset.asset_id!r} has no actor binding")
        if re.fullmatch(r"[a-f0-9]{64}", asset.content_sha256) is None:
            raise ValueError(f"asset {asset.asset_id!r} has an invalid SHA-256")
        if not asset.uri.strip():
            raise ValueError(f"asset {asset.asset_id!r} has no URI")
        if not asset.version_id.strip():
            raise ValueError(f"asset {asset.asset_id!r} has no version ID")
        by_actor.setdefault(asset.actor_id, []).append(asset)

    selections = dict(selected_asset_by_actor or {})
    unknown_selections = set(selections) - set(requested)
    if unknown_selections:
        raise ValueError("asset selections contain unknown actor IDs: " + ", ".join(sorted(unknown_selections)))

    references: list[ReferenceAsset] = []
    for actor_id in requested:
        candidates = by_actor.get(actor_id, [])
        if not candidates:
            raise ValueError(f"no character visual asset is bound to actor {actor_id!r}")
        selected_id = selections.get(actor_id)
        if selected_id is None:
            if len(candidates) != 1:
                raise ValueError(f"actor {actor_id!r} has multiple visual assets; select one explicitly")
            selected = candidates[0]
        else:
            matches = [asset for asset in candidates if asset.asset_id == selected_id]
            if len(matches) != 1:
                raise ValueError(f"selected asset {selected_id!r} is not bound to actor {actor_id!r}")
            selected = matches[0]
        references.append(ReferenceAsset(
            asset_id=selected.asset_id,
            role="character",
            content_sha256=selected.content_sha256,
            uri=selected.uri,
            actor_id=actor_id,
            version_id=selected.version_id,
        ))
    return tuple(references)
