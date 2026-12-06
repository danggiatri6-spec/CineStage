"""Strict top-level Pydantic envelope for Director Intent v1.

The checked-in JSON Schema remains the complete structural contract. Nested
payloads are retained losslessly here and validated against that schema by
validation.validate_director_intent().
"""

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Timebase(StrictModel):
    unit: Literal["seconds"]
    fps: float = Field(gt=0)
    duration: float = Field(gt=0)


class CoordinateSystem(StrictModel):
    handedness: Literal["right"]
    up: Literal["+Y"]
    forward: Literal["+Z"]
    unit: Literal["meters"]
    origin_description: str | None = None


class DirectorIntent(StrictModel):
    """Typed envelope; schema validation supplies the complete nested contract."""

    schema_version: Literal["1.0"]
    intent_id: str
    revision_id: str
    status: Literal[
        "draft", "proposed", "review_required", "approved", "locked", "superseded"
    ]
    timebase: Timebase
    coordinate_system: CoordinateSystem
    participants: list[dict[str, Any]] = Field(min_length=1)
    blocking: list[dict[str, Any]]
    performances: list[dict[str, Any]] = Field(min_length=1)
    interactions: list[dict[str, Any]]
    camera: dict[str, Any]
    beats: list[dict[str, Any]]
    constraints: list[dict[str, Any]]

    parent_revision_id: str | None = None
    project_id: str | None = None
    scene_id: str | None = None
    shot_id: str | None = None
    created_at: str | None = None
    created_by: str | None = None
    approved_at: str | None = None
    approved_by: str | None = None
    scene_anchors: list[dict[str, Any]] = Field(default_factory=list)
    validation: dict[str, Any] | None = None

    @field_validator("participants")
    @classmethod
    def participants_are_objects(cls, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if any(not isinstance(item, dict) for item in value):
            raise ValueError("participants must contain objects")
        return value
