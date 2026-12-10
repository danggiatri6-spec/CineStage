"""Cross-shot continuity validation for immutable AI-video manifests.

This module validates identity/reference continuity only. It does not infer
wardrobe changes, blocking, props, or visual similarity from prompts.
"""
from __future__ import annotations

from collections.abc import Sequence

from .control_manifest import ShotControlManifest


def validate_shot_continuity(manifests: Sequence[ShotControlManifest]) -> None:
    """Validate shot links and stable character references within continuity groups."""
    if not manifests:
        return
    if len({item.project_id for item in manifests}) != 1 or len({item.episode_id for item in manifests}) != 1:
        raise ValueError("continuity sequence must belong to one project and episode")

    indexes: dict[str, int] = {}
    for index, item in enumerate(manifests):
        if item.shot_id in indexes:
            raise ValueError(f"duplicate shot ID in continuity sequence: {item.shot_id}")
        indexes[item.shot_id] = index

    for index, item in enumerate(manifests):
        if item.continuity_previous_shot_id is not None:
            previous_id = item.continuity_previous_shot_id
            if previous_id not in indexes or indexes[previous_id] != index - 1:
                raise ValueError("previous continuity link must reference the immediately preceding shot")
            previous = manifests[index - 1]
            if previous.continuity_group != item.continuity_group:
                raise ValueError("linked shots must share a continuity group")
            if previous.continuity_next_shot_id != item.shot_id:
                raise ValueError("previous/next continuity links must be reciprocal")
        if item.continuity_next_shot_id is not None:
            next_id = item.continuity_next_shot_id
            if next_id not in indexes or indexes[next_id] != index + 1:
                raise ValueError("next continuity link must reference the immediately following shot")
            following = manifests[index + 1]
            if following.continuity_group != item.continuity_group:
                raise ValueError("linked shots must share a continuity group")
            if following.continuity_previous_shot_id != item.shot_id:
                raise ValueError("next/previous continuity links must be reciprocal")

    references_by_group: dict[str, dict[tuple[str, str], tuple[str, str | None, str, str]]] = {}
    for item in manifests:
        if not item.continuity_group:
            continue
        group = references_by_group.setdefault(item.continuity_group, {})
        for reference in item.references:
            if reference.role == "character":
                assert reference.actor_id is not None
                continuity_key = ("character", reference.actor_id)
            elif reference.role == "wardrobe":
                assert reference.actor_id is not None
                continuity_key = ("wardrobe", reference.actor_id)
            elif reference.role == "scene":
                continuity_key = ("scene", "scene")
            elif reference.role == "prop":
                continuity_key = ("prop", reference.asset_id)
            else:
                continue
            identity = (reference.asset_id, reference.version_id, reference.content_sha256, reference.uri)
            previous = group.get(continuity_key)
            if previous is not None and previous != identity:
                raise ValueError(
                    f"{reference.role} reference changed within continuity group "
                    f"{item.continuity_group!r} for {continuity_key[1]!r}"
                )
            group[continuity_key] = identity
