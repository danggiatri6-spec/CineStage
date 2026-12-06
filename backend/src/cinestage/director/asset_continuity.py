"""Typed, version-pinned appearance and set-state continuity contracts.

These snapshots are an additive contract. They do not mutate DirectorIntent v1
or infer a visual state from free-form prompt text.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CharacterAssetState(_Strict):
    actor_id: str = Field(min_length=1)
    character_version_id: str = Field(min_length=1)
    wardrobe_version_id: str = Field(min_length=1)
    appearance_version_id: str = Field(min_length=1)
    makeup_version_id: str | None = None
    injury_state_version_id: str | None = None


class SceneAssetState(_Strict):
    set_version_id: str = Field(min_length=1)
    dressing_version_id: str = Field(min_length=1)
    lighting_state_version_id: str = Field(min_length=1)


class AssetContinuitySnapshot(_Strict):
    shot_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    characters: tuple[CharacterAssetState, ...] = ()
    scene: SceneAssetState
    intentional_changes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AssetContinuityFinding:
    code: str
    severity: Literal["warning", "error"]
    shot_id: str
    previous_shot_id: str
    path: str
    message: str


_PINNED_FIELDS = (
    "character_version_id", "wardrobe_version_id", "appearance_version_id",
    "makeup_version_id", "injury_state_version_id",
)
_SCENE_FIELDS = ("set_version_id", "dressing_version_id", "lighting_state_version_id")


def validate_asset_continuity(
    snapshots: list[AssetContinuitySnapshot],
) -> list[AssetContinuityFinding]:
    """Compare adjacent snapshots in supplied editorial order.

    A changed field is an error unless its exact dotted path is listed in the
    current snapshot intentional_changes, e.g. characters.alice.wardrobe_version_id.
    Scene-state comparisons reset at scene boundaries.
    """
    findings: list[AssetContinuityFinding] = []
    for previous, current in zip(snapshots, snapshots[1:]):
        if previous.scene_id != current.scene_id:
            continue
        old_chars = {item.actor_id: item for item in previous.characters}
        new_chars = {item.actor_id: item for item in current.characters}
        for actor_id in sorted(old_chars.keys() & new_chars.keys()):
            old, new = old_chars[actor_id], new_chars[actor_id]
            for field in _PINNED_FIELDS:
                before, after = getattr(old, field), getattr(new, field)
                if before == after:
                    continue
                path = f"characters.{actor_id}.{field}"
                if path in current.intentional_changes:
                    continue
                findings.append(AssetContinuityFinding(
                    "continuity.character_asset_state_changed", "error", current.shot_id,
                    previous.shot_id, path,
                    f"Character {actor_id!r} changes {field} from {before!r} to {after!r} without an explicit continuity change declaration.",
                ))
        for field in _SCENE_FIELDS:
            before, after = getattr(previous.scene, field), getattr(current.scene, field)
            if before == after:
                continue
            path = f"scene.{field}"
            if path in current.intentional_changes:
                continue
            findings.append(AssetContinuityFinding(
                "continuity.scene_asset_state_changed", "error", current.shot_id,
                previous.shot_id, path,
                f"Scene changes {field} from {before!r} to {after!r} without an explicit continuity change declaration.",
            ))
    return findings
