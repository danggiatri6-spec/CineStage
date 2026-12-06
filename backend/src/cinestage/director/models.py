"""Strict Pydantic v2 models for the Director Intent v1 contract.

The JSON Schema remains the normative wire contract. These models mirror its
nested structures so application code can safely work with typed intent data.
"""

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class Vec3(StrictModel):
    x: float
    y: float
    z: float


class Quaternion(StrictModel):
    x: float
    y: float
    z: float
    w: float

    @model_validator(mode="after")
    def require_unit_length(self):
        import math
        norm = math.sqrt(self.x**2 + self.y**2 + self.z**2 + self.w**2)
        if norm < 1e-8 or abs(norm - 1.0) > 1e-3:
            raise ValueError(f"quaternion must be normalized (norm={norm:.6f})")
        return self


class Transform(StrictModel):
    position: Vec3
    rotation: Quaternion
    scale: Vec3 | None = None


class Interval(StrictModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)

    @model_validator(mode="after")
    def positive_duration(self):
        if self.start >= self.end:
            raise ValueError("interval must satisfy start < end")
        return self


class EntityRef(StrictModel):
    entity_id: str = Field(min_length=1)
    asset_version_id: str | None = None
    anchor: str | None = None
    body_part: str | None = None


class Target(StrictModel):
    entity: EntityRef | None = None
    point: Vec3 | None = None
    frame: Literal["world", "actor_root", "actor_local", "camera", "screen", "object_local"] | None = None
    anchor_id: str | None = None

    @model_validator(mode="after")
    def exactly_one_target_form(self):
        forms = int(self.entity is not None) + int(self.point is not None and self.frame is not None) + int(self.anchor_id is not None)
        if forms != 1:
            raise ValueError("target must specify exactly one of entity, point+frame, or anchor_id")
        if self.point is None and self.frame is not None:
            raise ValueError("frame is only valid with point")
        if self.point is not None and self.frame is None:
            raise ValueError("point requires frame")
        return self


class Participant(StrictModel):
    actor_id: str = Field(min_length=1)
    character_version_id: str = Field(min_length=1)
    display_name: str | None = None


class Anchor(StrictModel):
    anchor_id: str = Field(min_length=1)
    owner_id: str = Field(min_length=1)
    frame: Literal["world", "actor_root", "actor_local", "object_local"]
    transform: Transform


class PathPoint(StrictModel):
    time: float = Field(ge=0)
    transform: Transform


class SpacingConstraint(StrictModel):
    other_actor_id: str
    min_distance: float = Field(ge=0)
    max_distance: float = Field(ge=0)

    @model_validator(mode="after")
    def valid_distance_range(self):
        if self.min_distance > self.max_distance:
            raise ValueError("min_distance cannot exceed max_distance")
        return self


class Blocking(StrictModel):
    actor_id: str
    character_version_id: str
    root_transform: Transform
    screen_side: Literal["left", "center", "right", "offscreen_left", "offscreen_right"] | None = None
    screen_depth: float | None = None
    path: list[PathPoint] = Field(default_factory=list)
    spacing_constraints: list[SpacingConstraint] = Field(default_factory=list)


class Event(StrictModel):
    type: str = Field(min_length=1)
    interval: Interval
    target: Target | None = None
    intensity: float | None = Field(default=None, ge=0, le=1)
    transition_seconds: float | None = Field(default=None, ge=0)
    notes: str | None = None


class Hand(StrictModel):
    target: Target | None = None
    palm_orientation: Quaternion | None = None
    gesture: Literal["point", "open_palm", "grasp", "release", "wave", "touch", "support", "hold", "reach", "custom"] | None = None
    grip: Literal["open", "relaxed", "contact", "holding", "closed"] | None = None
    finger_detail: str | None = None
    events: list[Event] = Field(default_factory=list)


class TorsoOrientation(StrictModel):
    mode: Literal["maintain", "target", "offset"] | None = None
    target: Target | None = None
    offset: Quaternion | None = None


class WeightShift(StrictModel):
    support_side: Literal["left", "right", "both", "unknown"] | None = None
    center_of_mass_intent: str | None = None


class Performance(StrictModel):
    actor_id: str
    body_facing: Target | None = None
    torso_orientation: TorsoOrientation | None = None
    posture: str | None = None
    weight_shift: WeightShift | None = None
    movement: list[Event] = Field(default_factory=list)
    head_target: Target | None = None
    head_orientation_offset: Quaternion | None = None
    head_motion: list[Event] = Field(default_factory=list)
    gaze_target: Target | None = None
    gaze_mode: Literal["direct", "peripheral", "averted", "downcast", "search", "closed"] | None = None
    gaze_events: list[Event] = Field(default_factory=list)
    left_hand: Hand | None = None
    right_hand: Hand | None = None
    emotional_state: str | None = None
    intensity: float | None = Field(default=None, ge=0, le=1)
    performance_notes: str | None = None
    reaction_delay: float | None = Field(default=None, ge=0)
    tempo: Literal["slow", "measured", "natural", "brisk", "custom"] | None = None
    subtext: str | None = None


class Interaction(StrictModel):
    interaction_id: str
    type: Literal["look_at", "gesture_toward", "reach_toward", "touch", "hold", "support", "embrace", "handoff", "push", "pull", "block", "follow", "lead", "custom"]
    source: EntityRef
    target: EntityRef
    interval: Interval
    status: Literal["declared", "solved", "validated", "rejected", "unresolved"]
    prop_id: str | None = None
    body_part: str | None = None
    target_body_part: str | None = None
    transfer_complete_at: float | None = Field(default=None, ge=0)
    intent_strength: float | None = Field(default=None, ge=0, le=1)
    required: bool = False
    solver_output_ref: str | None = None
    validation_findings: list[str] = Field(default_factory=list)


class ScreenDirection(StrictModel):
    actor_id: str
    screen_side: Literal["left", "center", "right"]


class Composition(StrictModel):
    subject_priority: list[str] = Field(default_factory=list)
    headroom: str | None = None
    lead_room: str | None = None
    negative_space: str | None = None


class Camera(StrictModel):
    camera_id: str | None = None
    shot_size: Literal["ECU", "CU", "MCU", "MS", "MWS", "WS", "EWS", "custom"] | None = None
    angle: Literal["eye_level", "high", "low", "overhead", "dutch", "custom"] | None = None
    lens_intent: str | None = None
    camera_transform: Transform | None = None
    movement: list[Event] = Field(default_factory=list)
    focus_target: Target | None = None
    depth_of_field_intent: str | None = None
    composition: Composition | None = None
    screen_direction: list[ScreenDirection] = Field(default_factory=list)
    axis_id: str | None = None
    axis_side: Literal["A", "B", "neutral"] | None = None
    coverage_role: Literal["master", "two_shot", "over_shoulder", "single", "insert", "reaction", "custom"] | None = None


class Beat(StrictModel):
    beat_id: str
    interval: Interval
    dramatic_function: str
    initiator: str | None = None
    action: str | None = None
    reaction: str | None = None
    dialogue_ref: str | None = None
    dialogue_text: str | None = None
    emotional_turn: str | None = None
    attention_target: Target | None = None
    required_visual_outcome: str | None = None
    pause: float | None = Field(default=None, ge=0)
    overlap_policy: Literal["allow", "avoid", "sequential"] | None = None


class ConstraintOverride(StrictModel):
    actor_id: str
    reason: str
    at: str | None = None


class Constraint(StrictModel):
    constraint_id: str
    kind: str
    priority: Literal["hard", "soft", "advisory"]
    source: Literal["director", "imported_script", "AI_proposal", "system_rule"]
    status: Literal["declared", "solved", "validated", "rejected", "unresolved"]
    participants: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    solver_version: str | None = None
    evidence: list[str] = Field(default_factory=list)
    override: ConstraintOverride | None = None


class ValidationFindingModel(StrictModel):
    code: str
    severity: Literal["info", "warning", "error"]
    message: str
    constraint_id: str | None = None


class ValidationReport(StrictModel):
    validator_version: str | None = None
    validated_at: str | None = None
    overall_status: Literal["passed", "warnings", "failed", "not_run"] | None = None
    findings: list[ValidationFindingModel] = Field(default_factory=list)


class PropStateEvent(StrictModel):
    event_id: str = Field(min_length=1)
    prop_id: str = Field(min_length=1)
    time: float = Field(ge=0)
    state: Literal["unassigned", "owned_by_actor", "supported_by_actor", "placed_at", "in_transit"]
    actor_id: str | None = None
    hand: Literal["left", "right", "both"] | None = None
    body_part: str | None = None
    anchor_id: str | None = None
    from_actor_id: str | None = None
    to_actor_id: str | None = None
    interaction_id: str | None = None


class DirectorIntent(StrictModel):
    schema_version: Literal["1.0"]
    intent_id: str
    revision_id: str
    status: Literal["draft", "proposed", "review_required", "approved", "locked", "superseded"]
    timebase: Timebase
    coordinate_system: CoordinateSystem
    participants: list[Participant] = Field(min_length=1)
    blocking: list[Blocking] = Field(default_factory=list)
    performances: list[Performance] = Field(min_length=1)
    interactions: list[Interaction] = Field(default_factory=list)
    camera: Camera
    beats: list[Beat] = Field(default_factory=list)
    constraints: list[Constraint] = Field(default_factory=list)
    parent_revision_id: str | None = None
    project_id: str | None = None
    scene_id: str | None = None
    shot_id: str | None = None
    created_at: str | None = None
    created_by: str | None = None
    approved_at: str | None = None
    approved_by: str | None = None
    scene_anchors: list[Anchor] = Field(default_factory=list)
    prop_state_events: list[PropStateEvent] = Field(default_factory=list)
    validation: ValidationReport | None = None
