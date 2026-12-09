"""Bridge canonical Director coverage shots into provider-neutral AI controls.
References are accepted only as explicit content-addressed bindings supplied by caller.
"""
from __future__ import annotations
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlparse
from pydantic import ValidationError
from cinestage.execution.control_manifest import CameraIntent, MotionIntent, ReferenceAsset, ShotControlManifest
from cinestage.execution.continuity import validate_shot_continuity

class AIControlAdapterError(ValueError):
    """A Director shot cannot be represented without guessing."""

_SHOT_SIZE = {"EWS":"extreme_wide", "WS":"wide", "MS":"medium", "MCU":"close_up", "CU":"close_up", "ECU":"extreme_close_up"}

def _binding_refs(bindings: Mapping[str, Sequence[Mapping[str, Any]]], key: str) -> list[ReferenceAsset]:
    raw = bindings.get(key, ())
    if not isinstance(raw, (tuple, list)):
        raise AIControlAdapterError(f"asset binding {key!r} must be a list")
    refs = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise AIControlAdapterError(f"asset binding {key!r} entries must be objects")
        for field in ("asset_id", "uri", "content_sha256"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise AIControlAdapterError(f"invalid asset binding for {key!r}: non-empty {field} is required")
        try:
            refs.append(ReferenceAsset.model_validate(item))
        except ValidationError as exc:
            raise AIControlAdapterError(f"invalid asset binding for {key!r}: {exc}") from exc
    return refs

def _shot_prompt(plan: Mapping[str, Any]) -> str:
    parts = []
    summary = plan.get("scene_summary")
    if isinstance(summary, str) and summary.strip():
        parts.append(summary.strip())
    for beat in plan.get("beats", ()):
        if not isinstance(beat, Mapping):
            continue
        action, dialogue = beat.get("action"), beat.get("dialogue_text")
        if isinstance(action, str) and action.strip():
            parts.append(action.strip())
        if isinstance(dialogue, str) and dialogue.strip():
            parts.append("Dialogue (preserve exact wording): " + dialogue.strip())
    return "\n".join(dict.fromkeys(parts))

def director_sequence_to_manifests(
    coverage_sequence: Mapping[str, Any], *, project_id: str, episode_id: str,
    asset_bindings: Mapping[str, Sequence[Mapping[str, Any]]],
    required_controls: frozenset[str] = frozenset(), negative_prompt: str = "",
    aspect_ratio: str = "16:9",
    references_by_shot_id: Mapping[str, Sequence[ReferenceAsset | Mapping[str, Any]]] | None = None,
) -> tuple[ShotControlManifest, ...]:
    """Convert frame-based coverage shots into ordered AI manifests.
    Binding keys: actor IDs, scene:<scene_id>, prop:<entity_id>, wardrobe:<entity_id>.
    Every participant must have an explicit character reference binding.
    """
    if not project_id.strip() or not episode_id.strip():
        raise AIControlAdapterError("project_id and episode_id are required")
    if not isinstance(coverage_sequence, Mapping):
        raise AIControlAdapterError("coverage_sequence must be an object")
    shots, fps = coverage_sequence.get("shots"), coverage_sequence.get("fps")
    if not isinstance(shots, list) or not shots:
        raise AIControlAdapterError("coverage_sequence.shots must be a non-empty list")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or fps <= 0 or fps > 120:
        raise AIControlAdapterError("coverage_sequence.fps must be in (0, 120]")
    timeline = coverage_sequence.get("timeline")
    if not isinstance(timeline, Mapping) or timeline.get("unit") != "frames":
        raise AIControlAdapterError("coverage_sequence.timeline must declare frame units")
    total_frames = timeline.get("total_frames")
    if isinstance(total_frames, bool) or not isinstance(total_frames, int) or total_frames <= 0:
        raise AIControlAdapterError("coverage_sequence.timeline.total_frames must be a positive integer")
    cursor = 0
    for index, item in enumerate(shots):
        if not isinstance(item, Mapping):
            raise AIControlAdapterError(f"shots[{index}] must be an object")
        start, end, duration = item.get("start_frame"), item.get("end_frame"), item.get("duration_frames")
        if any(isinstance(value, bool) or not isinstance(value, int) for value in (start, end, duration)):
            raise AIControlAdapterError(f"shots[{index}] must declare integer start_frame, end_frame, and duration_frames")
        if start != cursor or end <= start or end - start != duration:
            raise AIControlAdapterError(
                f"shots[{index}] has a gap, overlap, or inconsistent exclusive frame boundary"
            )
        cursor = end
    if cursor != total_frames:
        raise AIControlAdapterError("shot sequence does not exactly cover timeline.total_frames")
    if not isinstance(asset_bindings, Mapping):
        raise AIControlAdapterError("asset_bindings must be an explicit mapping")
    if references_by_shot_id is None:
        references_by_shot_id = {}
    if not isinstance(references_by_shot_id, Mapping):
        raise AIControlAdapterError("references_by_shot_id must be an explicit mapping")
    shot_ids = {item.get("shot_id") for item in shots if isinstance(item, Mapping)}
    unknown_reference_shots = set(references_by_shot_id) - shot_ids
    if unknown_reference_shots:
        raise AIControlAdapterError("references supplied for unknown shot IDs: " + ", ".join(sorted(map(str, unknown_reference_shots))))
    manifests, seen = [], set()
    for index, shot in enumerate(shots):
        if not isinstance(shot, Mapping):
            raise AIControlAdapterError(f"shots[{index}] must be an object")
        shot_id = shot.get("shot_id")
        if not isinstance(shot_id, str) or not shot_id.strip() or shot_id in seen:
            raise AIControlAdapterError(f"shots[{index}] has a missing or duplicate shot_id")
        seen.add(shot_id)
        frames, plan = shot.get("duration_frames"), shot.get("director_plan")
        if isinstance(frames, bool) or not isinstance(frames, int) or frames <= 0:
            raise AIControlAdapterError(f"{shot_id}: duration_frames must be a positive integer")
        if not isinstance(plan, Mapping):
            raise AIControlAdapterError(f"{shot_id}: director_plan is required")
        participants = plan.get("participants", ())
        if not isinstance(participants, (tuple, list)):
            raise AIControlAdapterError(f"{shot_id}: participants must be a list")
        refs, actor_ids = [], []
        for participant in participants:
            if not isinstance(participant, Mapping):
                raise AIControlAdapterError(f"{shot_id}: invalid participant")
            actor_id = participant.get("actor_id")
            if not isinstance(actor_id, str) or not actor_id.strip():
                raise AIControlAdapterError(f"{shot_id}: participant actor_id is required")
            if actor_id in actor_ids:
                raise AIControlAdapterError(f"{shot_id}: duplicate participant actor_id {actor_id!r}")
            actor_ids.append(actor_id)
            actor_refs = _binding_refs(asset_bindings, actor_id)
            character_refs = [ref for ref in actor_refs if ref.role == "character"]
            if not character_refs:
                raise AIControlAdapterError(f"{shot_id}: missing character asset binding for actor {actor_id!r}")
            if any(ref.actor_id != actor_id for ref in character_refs):
                raise AIControlAdapterError(f"{shot_id}: character reference actor_id mismatch for {actor_id!r}")
            refs.extend(actor_refs)
        scene_id = shot.get("scene_id") or plan.get("scene_id")
        if scene_id:
            refs.extend(_binding_refs(asset_bindings, f"scene:{scene_id}"))
        for event in plan.get("prop_state_events", ()):
            if isinstance(event, Mapping) and isinstance(event.get("entity_id"), str):
                refs.extend(_binding_refs(asset_bindings, f"prop:{event['entity_id']}"))
        for constraint in plan.get("hard_constraints", ()):
            if isinstance(constraint, Mapping) and isinstance(constraint.get("entity_id"), str):
                refs.extend(_binding_refs(asset_bindings, f"wardrobe:{constraint['entity_id']}"))
        # Asset Bible references are resolved upstream from approved, pinned
        # versions and signed provider-media URLs. This adapter validates their
        # shot/actor scope but never resolves or fabricates those URLs itself.
        explicit_refs = references_by_shot_id.get(shot_id, ())
        if not isinstance(explicit_refs, (tuple, list)):
            raise AIControlAdapterError(f"{shot_id}: explicit references must be a list")
        for raw_ref in explicit_refs:
            try:
                ref = raw_ref if isinstance(raw_ref, ReferenceAsset) else ReferenceAsset.model_validate(raw_ref)
            except (ValidationError, TypeError) as exc:
                raise AIControlAdapterError(f"{shot_id}: invalid explicit Asset Bible reference: {exc}") from exc
            if ref.version_id is None or not ref.version_id.strip():
                raise AIControlAdapterError(f"{shot_id}: Asset Bible references must pin an approved asset version")
            parsed_uri = urlparse(ref.uri)
            if parsed_uri.scheme != "https" or not parsed_uri.netloc or parsed_uri.username or parsed_uri.password:
                raise AIControlAdapterError(f"{shot_id}: Asset Bible references require a signed HTTPS media URL")
            if ref.role == "character" and ref.actor_id not in actor_ids:
                raise AIControlAdapterError(f"{shot_id}: character reference is not bound to a shot participant")
            if ref.role == "wardrobe" and ref.actor_id not in actor_ids:
                raise AIControlAdapterError(f"{shot_id}: wardrobe wearer is not a shot participant")
            refs.append(ref)
        unique = {}
        for ref in refs:
            if ref.asset_id in unique and unique[ref.asset_id] != ref:
                raise AIControlAdapterError(f"{shot_id}: conflicting bindings for asset {ref.asset_id!r}")
            unique[ref.asset_id] = ref
        character_refs_by_actor: dict[str, list[ReferenceAsset]] = {}
        for ref in unique.values():
            if ref.role == "character":
                if ref.actor_id not in actor_ids:
                    raise AIControlAdapterError(f"{shot_id}: character reference is not bound to a shot participant")
                character_refs_by_actor.setdefault(ref.actor_id, []).append(ref)
        for actor_id in actor_ids:
            actor_character_refs = character_refs_by_actor.get(actor_id, [])
            if len(actor_character_refs) != 1:
                raise AIControlAdapterError(
                    f"{shot_id}: actor {actor_id!r} must have exactly one character identity reference"
                )
        scene_refs = [ref for ref in unique.values() if ref.role == "scene"]
        if len(scene_refs) > 1:
            raise AIControlAdapterError(f"{shot_id}: at most one scene reference may be bound to a shot")
        camera = plan.get("camera") or {}
        if not isinstance(camera, Mapping):
            raise AIControlAdapterError(f"{shot_id}: camera intent must be an object")
        raw_size = shot.get("shot_size") or camera.get("shot_size")
        # Director camera movement is commonly a timed list of Events. The
        # provider-neutral manifest currently accepts one coarse movement
        # token only; do not coerce a structured event list into a guarantee.
        if not isinstance(raw_size, str):
            raw_size = None
        movement = camera.get("movement")
        supported_movements = {"static", "pan", "tilt", "dolly", "tracking", "handheld", "crane"}
        if not isinstance(movement, str) or movement not in supported_movements:
            movement = None
        prompt = _shot_prompt(plan)
        if not prompt:
            raise AIControlAdapterError(f"{shot_id}: no grounded scene or beat description is available")
        actions = [str(b["action"]).strip() for b in plan.get("beats", ())
                   if isinstance(b, Mapping) and isinstance(b.get("action"), str) and b["action"].strip()]
        scene_group = f"scene:{scene_id}" if scene_id else None
        try:
            manifest = ShotControlManifest(
                project_id=project_id, episode_id=episode_id, shot_id=shot_id,
                duration_seconds=frames / float(fps), prompt=prompt, negative_prompt=negative_prompt,
                references=tuple(unique.values()),
                camera=CameraIntent(shot_size=_SHOT_SIZE.get(raw_size), movement=movement,
                                    frame_rate=float(fps), aspect_ratio=aspect_ratio),
                motion=MotionIntent(description="; ".join(actions) or None),
                continuity_group=scene_group, required_controls=required_controls,
            )
        except ValidationError as exc:
            raise AIControlAdapterError(f"{shot_id}: manifest validation failed: {exc}") from exc
        manifests.append(manifest)
    linked = []
    for i, manifest in enumerate(manifests):
        prev_id = manifests[i-1].shot_id if i and manifest.continuity_group and manifests[i-1].continuity_group == manifest.continuity_group else None
        next_id = manifests[i+1].shot_id if i+1 < len(manifests) and manifest.continuity_group and manifests[i+1].continuity_group == manifest.continuity_group else None
        linked.append(manifest.model_copy(update={"continuity_previous_shot_id":prev_id,"continuity_next_shot_id":next_id}))
    result = tuple(linked)
    try:
        validate_shot_continuity(result)
    except ValueError as exc:
        raise AIControlAdapterError(f"shot continuity validation failed: {exc}") from exc
    return result
