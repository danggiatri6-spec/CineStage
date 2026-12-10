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


def build_character_references_from_bible(
    actor_ids: Iterable[str],
    bible,
    *,
    actor_id_by_entity: Mapping[str, str],
    media_uri_by_reference_id: Mapping[str, str],
    selected_reference_by_actor: Mapping[str, str] | None = None,
) -> tuple[ReferenceAsset, ...]:
    """Resolve references from approved active Asset Bible versions.

    actor_id_by_entity is an explicit screenplay/CelStudio identity bridge;
    entity IDs are never treated as actor IDs implicitly. Media URIs must be
    short-lived HTTPS URLs issued by the configured provider-media resolver.
    A single approved reference may be selected automatically; ambiguity
    requires an explicit reference ID selection.
    """
    from urllib.parse import urlparse
    from cinestage.assets.bible import AssetBible, AssetKind

    if not isinstance(bible, AssetBible):
        raise TypeError("bible must be an AssetBible")
    try:
        bible.require_generation_ready()
    except ValueError as exc:
        raise ValueError(f"Asset Bible is not generation-ready: {exc}") from exc
    requested = tuple(actor_ids)
    if any(not isinstance(actor_id, str) or not actor_id.strip() for actor_id in requested):
        raise ValueError("actor IDs must be non-empty strings")
    if len(requested) != len(set(requested)):
        raise ValueError("actor IDs must be unique")
    if not isinstance(actor_id_by_entity, Mapping) or not isinstance(media_uri_by_reference_id, Mapping):
        raise TypeError("explicit actor and media URI mappings are required")
    selections = dict(selected_reference_by_actor or {})
    if set(selections) - set(requested):
        raise ValueError("reference selections contain unknown actor IDs")

    entity_by_actor: dict[str, str] = {}
    for entity_id, actor_id in actor_id_by_entity.items():
        if not isinstance(entity_id, str) or not entity_id.strip() or not isinstance(actor_id, str) or not actor_id.strip():
            raise ValueError("actor/entity mappings must contain non-empty strings")
        if actor_id in entity_by_actor:
            raise ValueError(f"actor {actor_id!r} is mapped to multiple Asset Bible entities")
        entity_by_actor[actor_id] = entity_id

    assets_by_entity = {asset.entity_id: asset for asset in bible.assets}
    references: list[ReferenceAsset] = []
    used_assets: set[str] = set()
    for actor_id in requested:
        entity_id = entity_by_actor.get(actor_id)
        if entity_id is None:
            raise ValueError(f"actor {actor_id!r} has no explicit Asset Bible entity mapping")
        asset = assets_by_entity.get(entity_id)
        if asset is None or asset.kind != AssetKind.CHARACTER:
            raise ValueError(f"actor {actor_id!r} is not bound to a character Asset Bible record")
        version = asset.active_version
        if version is None or not version.approved:
            raise ValueError(f"character asset for actor {actor_id!r} has no approved active version")
        if asset.locks.continuity and not version.locked:
            raise ValueError(f"character asset for actor {actor_id!r} is not continuity-locked")
        candidates = [
            ref for ref in version.reference_images
            if ref.approved and ref.asset_version_id == version.version_id
        ]
        if not candidates:
            raise ValueError(f"character asset for actor {actor_id!r} has no approved reference image")
        selected_id = selections.get(actor_id)
        if selected_id is None:
            if len(candidates) != 1:
                raise ValueError(f"actor {actor_id!r} has multiple approved references; select one explicitly")
            selected = candidates[0]
        else:
            matches = [ref for ref in candidates if ref.reference_id == selected_id]
            if len(matches) != 1:
                raise ValueError(f"selected reference {selected_id!r} is not approved for actor {actor_id!r}")
            selected = matches[0]
        uri = media_uri_by_reference_id.get(selected.reference_id)
        if not isinstance(uri, str) or not uri.strip():
            raise ValueError(f"approved reference {selected.reference_id!r} has no resolved provider media URL")
        parsed = urlparse(uri)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("provider media reference URLs must be HTTPS URLs without embedded credentials")
        if not selected.content_sha256 or selected.content_sha256 != selected.reference_id:
            raise ValueError("Asset Bible reference hash does not match its content-addressed media ID")
        if asset.asset_id in used_assets:
            raise ValueError("one character asset cannot be bound to multiple actors")
        used_assets.add(asset.asset_id)
        references.append(ReferenceAsset(
            asset_id=asset.asset_id,
            role="character",
            content_sha256=selected.content_sha256,
            uri=uri,
            actor_id=actor_id,
            version_id=version.version_id,
        ))
    return tuple(references)



def build_scene_wardrobe_prop_references_from_bible(
    entity_ids: Iterable[str],
    bible,
    *,
    media_uri_by_reference_id: Mapping[str, str],
    selected_reference_by_entity: Mapping[str, str] | None = None,
    actor_entity_by_actor: Mapping[str, str] | None = None,
    wardrobe_actor_by_entity: Mapping[str, str] | None = None,
) -> tuple[ReferenceAsset, ...]:
    """Resolve approved scene, wardrobe, and prop references from an Asset Bible.

    Wardrobe references must be connected to an explicitly mapped actor by a
    WEARS relationship. The function never infers a wearer from names or prompts.
    """
    from urllib.parse import urlparse
    from cinestage.assets.bible import AssetBible, AssetKind, AssetRelationshipKind

    if not isinstance(bible, AssetBible):
        raise TypeError("bible must be an AssetBible")
    requested = tuple(entity_ids)
    if any(not isinstance(item, str) or not item.strip() for item in requested):
        raise ValueError("asset entity IDs must be non-empty strings")
    if len(requested) != len(set(requested)):
        raise ValueError("asset entity IDs must be unique")
    selections = dict(selected_reference_by_entity or {})
    if set(selections) - set(requested):
        raise ValueError("reference selections contain unknown entity IDs")
    actors = dict(actor_entity_by_actor or {})
    wardrobe_actors = dict(wardrobe_actor_by_entity or {})
    if any(not actor.strip() or not entity.strip() for actor, entity in actors.items()):
        raise ValueError("actor/entity mappings must contain non-empty strings")
    if any(not entity.strip() or not actor.strip() for entity, actor in wardrobe_actors.items()):
        raise ValueError("wardrobe/actor mappings must contain non-empty strings")

    assets = {asset.entity_id: asset for asset in bible.assets}
    wears = {
        (rel.source_entity_id, rel.target_entity_id)
        for rel in bible.relationships
        if rel.kind == AssetRelationshipKind.WEARS
    }
    role_by_kind = {
        AssetKind.ENVIRONMENT: "scene",
        AssetKind.WARDROBE: "wardrobe",
        AssetKind.PROP: "prop",
    }
    results: list[ReferenceAsset] = []
    used_asset_ids: set[str] = set()
    for entity_id in requested:
        asset = assets.get(entity_id)
        if asset is None or asset.kind not in role_by_kind:
            raise ValueError(f"entity {entity_id!r} is not an approved scene, wardrobe, or prop asset")
        version = asset.active_version
        if version is None or not version.approved:
            raise ValueError(f"asset {entity_id!r} has no approved active version")
        if asset.locks.continuity and not version.locked:
            raise ValueError(f"asset {entity_id!r} is continuity-locked but its version is not locked")
        candidates = [
            ref for ref in version.reference_images
            if ref.approved and ref.asset_version_id == version.version_id
            and ref.content_sha256 == ref.reference_id
        ]
        if not candidates:
            raise ValueError(f"asset {entity_id!r} has no approved content-addressed reference image")
        selected_id = selections.get(entity_id)
        if selected_id is None:
            if len(candidates) != 1:
                raise ValueError(f"asset {entity_id!r} has multiple approved references; select one explicitly")
            selected = candidates[0]
        else:
            matches = [ref for ref in candidates if ref.reference_id == selected_id]
            if len(matches) != 1:
                raise ValueError(f"selected reference {selected_id!r} is not approved for asset {entity_id!r}")
            selected = matches[0]
        uri = media_uri_by_reference_id.get(selected.reference_id)
        if not isinstance(uri, str) or not uri.strip():
            raise ValueError(f"reference {selected.reference_id!r} has no resolved provider media URL")
        parsed = urlparse(uri)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("provider media reference URLs must be HTTPS URLs without embedded credentials")

        actor_id = None
        if asset.kind == AssetKind.WARDROBE:
            actor_id = wardrobe_actors.get(entity_id)
            if actor_id is None:
                raise ValueError(f"wardrobe asset {entity_id!r} requires an explicit actor assignment")
            actor_entity = actors.get(actor_id)
            if actor_entity is None:
                raise ValueError(f"wardrobe wearer {actor_id!r} has no explicit character entity mapping")
            if (actor_entity, entity_id) not in wears:
                raise ValueError(f"Asset Bible has no WEARS relationship for actor {actor_id!r} and wardrobe {entity_id!r}")
        if asset.asset_id in used_asset_ids:
            raise ValueError("duplicate Asset Bible asset binding")
        used_asset_ids.add(asset.asset_id)
        results.append(ReferenceAsset(
            asset_id=asset.asset_id,
            role=role_by_kind[asset.kind],
            content_sha256=selected.content_sha256,
            uri=uri,
            actor_id=actor_id,
            version_id=version.version_id,
        ))
    return tuple(results)
