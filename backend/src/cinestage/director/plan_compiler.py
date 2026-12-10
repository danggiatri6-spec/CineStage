"""Pure Director Intent -> provider-neutral plan -> prompt package compiler."""
from __future__ import annotations
import hashlib
import json
from typing import Any, Iterable
from pydantic import BaseModel
from .compiler_models import AssetBinding, AssetReference, AssetSnapshot, CapabilityFinding, CompilationRequest, DirectorExecutionPlan, DirectorPlan, PromptPackage, ProviderCapabilities, RoutePlan

COMPILER_VERSION = "0.2.0"
PROMPT_TEMPLATE_VERSION = "1.1.0"
PLAN_VERSION = "1.1"

class DirectorPlanCompilationError(ValueError):
    """Compilation cannot safely proceed without violating approved director intent."""

def _plain(value: Any) -> Any:
    return value.model_dump(mode="json", exclude_none=True) if isinstance(value, BaseModel) else value

def _canonical(value: Any) -> str:
    return json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()

def _finding(code: str, severity: str, path: str, message: str, blocking: bool = False):
    return CapabilityFinding(code=code, severity=severity, path=path, message=message, blocking=blocking)

def _path_supported(path: str, caps: ProviderCapabilities) -> bool:
    if path in caps.unsupported_fields:
        return False
    if not caps.supported_fields:
        return True
    return any(path == item or path.startswith(item + ".") or item.startswith(path + ".") for item in caps.supported_fields)

def _asset_index(snapshot: AssetSnapshot) -> dict[str, AssetBinding]:
    return {a.entity_id: a for a in snapshot.assets}

def _referenced_ids(node: Any) -> set[str]:
    result: set[str] = set()
    def walk(value: Any):
        if isinstance(value, dict):
            for key in ("entity_id", "actor_id", "prop_id"):
                if value.get(key):
                    result.add(value[key])
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(node)
    return result

def _summary(intent: dict[str, Any], assets: dict[str, AssetBinding]) -> str:
    cast = []
    for p in intent.get("participants", []):
        asset = assets.get(p["actor_id"])
        name = p.get("display_name") or (asset.name if asset else p["actor_id"])
        cast.append(f"{name} ({p['actor_id']})" + (f": {asset.description}" if asset and asset.description else ""))
    beats = []
    for b in intent.get("beats", []):
        interval = b.get("interval", {})
        action = b.get("action") or b.get("dramatic_function", "beat")
        reaction = f"; reaction: {b['reaction']}" if b.get("reaction") else ""
        beats.append(f"{interval.get('start', 0):g}-{interval.get('end', 0):g}s: {action}{reaction}")
    return "Cast: " + ("; ".join(cast) or "unspecified") + ". " + ("Beats: " + "; ".join(beats) if beats else "Follow the declared blocking and performance.")

def _continuity(intent: dict[str, Any]) -> tuple[str, ...]:
    rules = [
        "Preserve exact character identity, face, body proportions, hair and wardrobe from the bound asset versions.",
        "Preserve spatial relationships, screen direction, eyelines and camera axis across the shot.",
        "Maintain prop identity, hand occupancy and ownership timeline; never duplicate, teleport or prematurely transfer props.",
        "Keep environment layout, lighting direction and persistent set dressing consistent.",
        "Do not invent characters, props, actions, dialogue or cuts absent from the approved director intent.",
    ]
    for item in intent.get("interactions", []):
        if item.get("type") == "handoff":
            rules.append(f"Prop {item.get('prop_id')} transfers from {item.get('source', {}).get('entity_id')} to {item.get('target', {}).get('entity_id')} only at {item.get('transfer_complete_at')} seconds.")
    return tuple(rules)

def _render(plan: DirectorPlan, snapshot: AssetSnapshot, route: str, positive_notes: Iterable[str], negative_notes: Iterable[str]):
    lines = [
        f"Create a cinematic {route} for scene {plan.scene_id or 'unspecified'}, shot {plan.shot_id or 'unspecified'}.",
        f"Duration {plan.duration_seconds:g}s, {plan.fps:g} fps, {plan.aspect_ratio}, {plan.resolution}.",
        plan.scene_summary,
    ]
    for ref in plan.asset_references:
        asset = next((a for a in snapshot.assets if a.entity_id == ref.entity_id), None)
        if asset:
            lines.append(f"Asset {asset.name} [{asset.entity_id}, version {asset.version_id}]: {asset.description or asset.asset_type}.")
    for label, values in (("Blocking", plan.blocking), ("Performance", plan.performances), ("Interaction", plan.interactions),
                          ("Prop state", plan.prop_state_events), ("Scene anchor", plan.scene_anchors),
                          ("Dramatic beat", plan.beats), ("Hard director constraint", plan.hard_constraints),
                          ("Soft director guidance", plan.soft_constraints)):
        for item in values:
            lines.append(label + ": " + json.dumps(item, ensure_ascii=False, sort_keys=True))
    lines.append("Camera: " + json.dumps(plan.camera, ensure_ascii=False, sort_keys=True))
    lines.extend("Continuity: " + rule for rule in plan.continuity_requirements)
    lines.extend("Director instruction: " + note for note in positive_notes)
    negative = [
        "No identity drift, face or wardrobe changes, extra/fused fingers, duplicated or disappearing props.",
        "No unintended body rotation, gaze drift, hand-target substitution, failed contact or premature ownership transfer.",
        "No unrequested cuts, camera-axis crossing, screen-direction reversal, background changes or extra characters.",
    ]
    negative.extend(negative_notes)
    return "\n".join(lines), "\n".join(negative)

def compile_director_plan(
    intent: Any, asset_snapshot: AssetSnapshot, capabilities: ProviderCapabilities,
    request: CompilationRequest, *, revision_status: str | None = None,
) -> DirectorExecutionPlan:
    """Compile frozen inputs. This function never contacts providers or creates jobs.

    revision_status may carry the authoritative approval state from the durable
    RevisionStore; it does not mutate the immutable authored intent payload or
    its content hash.
    """
    raw = _plain(intent)
    if not isinstance(raw, dict) or not raw:
        raise DirectorPlanCompilationError("DirectorIntent is empty")
    effective_status = revision_status or raw.get("status")
    if effective_status not in ("approved", "locked"):
        raise DirectorPlanCompilationError("Only approved or locked DirectorIntent revisions can be compiled for production")
    duration = request.duration_seconds if request.duration_seconds is not None else raw.get("timebase", {}).get("duration")
    fps = request.fps if request.fps is not None else raw.get("timebase", {}).get("fps")
    if duration is None or fps is None:
        raise DirectorPlanCompilationError("duration and fps must be declared")
    if request.mode == "keyframe" and "keyframe" not in capabilities.supported_modes:
        raise DirectorPlanCompilationError("Provider does not support keyframe generation")
    if request.mode == "video" and "video" not in capabilities.supported_modes:
        raise DirectorPlanCompilationError("Provider does not support video generation")
    if request.mode == "hybrid" and not {"keyframe", "video"} <= set(capabilities.supported_modes):
        raise DirectorPlanCompilationError("Hybrid mode requires both keyframe and video capabilities")

    findings: list[CapabilityFinding] = []
    asset_index = _asset_index(asset_snapshot)
    referenced = _referenced_ids(raw)
    participant_ids = {p.get("actor_id") for p in raw.get("participants", [])}
    # Every participant and every referenced prop/environment must resolve to an immutable asset version.
    for entity_id in sorted((referenced | participant_ids) - set(asset_index)):
        findings.append(_finding("asset.missing_binding", "requires_director_review", f"assets.{entity_id}", f"No immutable asset binding for '{entity_id}'.", True))
    for participant in raw.get("participants", []):
        binding = asset_index.get(participant.get("actor_id"))
        expected = participant.get("character_version_id")
        if binding and expected and binding.version_id != expected:
            findings.append(_finding("asset.character_version_mismatch", "requires_director_review",
                f"assets.{participant['actor_id']}.version_id",
                f"DirectorIntent pins character version {expected}, but snapshot binds {binding.version_id}.", True))
    refs = tuple(AssetReference(entity_id=a.entity_id, asset_id=a.asset_id, version_id=a.version_id, asset_type=a.asset_type, content_hash=a.content_hash, reference_images=a.reference_images) for a in asset_snapshot.assets if a.entity_id in referenced or a.entity_id in participant_ids)
    if asset_snapshot.environment_asset_id and asset_snapshot.environment_asset_id not in referenced:
        env = asset_index[asset_snapshot.environment_asset_id]
        refs += (AssetReference(entity_id=env.entity_id, asset_id=env.asset_id, version_id=env.version_id, asset_type=env.asset_type, content_hash=env.content_hash, reference_images=env.reference_images),)
    if request.scene_id and raw.get("scene_id") and request.scene_id != raw["scene_id"]:
        findings.append(_finding("scope.scene_mismatch", "requires_director_review", "scene_id", "Request scene differs from approved intent.", True))
    if request.shot_id and raw.get("shot_id") and request.shot_id != raw["shot_id"]:
        findings.append(_finding("scope.shot_mismatch", "requires_director_review", "shot_id", "Request shot differs from approved intent.", True))

    intent_hash, snapshot_hash = _digest(raw), _digest(asset_snapshot)
    plan = DirectorPlan(
        plan_version=PLAN_VERSION, compiler_version=COMPILER_VERSION,
        intent_id=raw["intent_id"], intent_revision_id=raw["revision_id"], intent_sha256=intent_hash,
        task_mode=request.mode, duration_seconds=duration, fps=fps, aspect_ratio=request.aspect_ratio, resolution=request.resolution,
        scene_id=request.scene_id or raw.get("scene_id"), shot_id=request.shot_id or raw.get("shot_id"),
        scene_summary=_summary(raw, asset_index), participants=tuple(raw.get("participants", [])),
        blocking=tuple(raw.get("blocking", [])), performances=tuple(raw.get("performances", [])),
        interactions=tuple(raw.get("interactions", [])), prop_state_events=tuple(raw.get("prop_state_events", [])),
        scene_anchors=tuple(raw.get("scene_anchors", [])), camera=raw.get("camera", {}),
        beats=tuple(raw.get("beats", [])), hard_constraints=tuple(c for c in raw.get("constraints", []) if c.get("priority") == "hard"),
        soft_constraints=tuple(c for c in raw.get("constraints", []) if c.get("priority") != "hard"),
        asset_references=refs, continuity_requirements=_continuity(raw))

    for path in ("participants", "blocking", "performances", "interactions", "prop_state_events", "camera", "beats", "constraints"):
        if not _path_supported(path, capabilities):
            severity = "requires_director_review" if path in ("blocking", "performances", "interactions", "prop_state_events") else "degraded"
            findings.append(_finding("provider.field_unsupported", severity, path, f"Provider does not support director field '{path}'.", severity == "requires_director_review"))
    if not capabilities.supports_multi_character and len(participant_ids) > 1:
        findings.append(_finding("provider.multi_character_unsupported", "requires_director_review", "participants", "Provider cannot preserve a multi-character shot.", True))
    if not capabilities.supports_camera_motion and raw.get("camera", {}).get("movement"):
        findings.append(_finding("provider.camera_motion_unsupported", "degraded", "camera.movement", "Camera motion cannot be applied; retained in neutral plan."))
    if capabilities.max_duration_seconds is not None and duration > capabilities.max_duration_seconds:
        findings.append(_finding("provider.duration_exceeded", "unsupported", "duration_seconds", f"{duration:g}s exceeds maximum {capabilities.max_duration_seconds:g}s.", True))
    if capabilities.min_duration_seconds is not None and duration < capabilities.min_duration_seconds:
        findings.append(_finding("provider.duration_below_minimum", "unsupported", "duration_seconds", f"{duration:g}s is below minimum {capabilities.min_duration_seconds:g}s.", True))
    if capabilities.supported_fps and fps not in capabilities.supported_fps:
        findings.append(_finding("provider.fps_unsupported", "degraded", "fps", f"{fps:g} fps is not declared supported."))
    if capabilities.supported_aspect_ratios and request.aspect_ratio not in capabilities.supported_aspect_ratios:
        findings.append(_finding("provider.aspect_ratio_unsupported", "unsupported", "aspect_ratio", f"Unsupported aspect ratio {request.aspect_ratio}.", True))
    if capabilities.supported_resolutions and request.resolution not in capabilities.supported_resolutions:
        findings.append(_finding("provider.resolution_unsupported", "unsupported", "resolution", f"Unsupported resolution {request.resolution}.", True))
    total_refs = sum(len(a.reference_images) for a in refs)
    if capabilities.max_reference_images is not None and total_refs > capabilities.max_reference_images:
        findings.append(_finding("provider.reference_limit_exceeded", "degraded", "asset_references", f"{total_refs} reference images exceed limit {capabilities.max_reference_images}; all retained for explicit selection."))
    if not capabilities.supports_character_references and any(a.asset_type == "character" for a in refs):
        findings.append(_finding("provider.character_references_unsupported", "requires_director_review", "asset_references", "Provider cannot consume character references.", True))
    if not capabilities.supports_environment_references and any(a.asset_type == "environment" for a in refs):
        findings.append(_finding("provider.environment_references_unsupported", "degraded", "asset_references", "Provider cannot consume environment references."))

    blocking = any(f.blocking for f in findings)
    plan = plan.model_copy(update={"findings": tuple(findings)})
    routes: list[RoutePlan] = []
    for route in (("keyframe", "video") if request.mode == "hybrid" else (request.mode,)):
        positive, negative = _render(plan, asset_snapshot, route, request.positive_prompt_notes, request.negative_prompt_notes)
        if not capabilities.supports_negative_prompt:
            # Do not silently discard the director's negative constraints: fold them into the neutral positive prompt.
            positive += "\nConstraints to avoid: " + negative
            findings.append(_finding("provider.negative_prompt_folded", "degraded", "negative_prompt", "Provider has no negative-prompt field; avoidance constraints were folded into the positive prompt."))
        params = {
            "duration_seconds": duration if route == "video" else None,
            "fps": fps, "aspect_ratio": request.aspect_ratio, "resolution": request.resolution,
            "keyframe_count": request.keyframe_count if route == "keyframe" else None,
            "reference_images": [uri for a in refs for uri in a.reference_images],
            "asset_bindings": [a.model_dump(mode="json") for a in refs],
            "intent_revision_id": raw["revision_id"], "intent_sha256": intent_hash,
            "asset_snapshot_id": asset_snapshot.snapshot_id, "asset_snapshot_sha256": snapshot_hash,
            "negative_prompt_supported": capabilities.supports_negative_prompt,
        }
        package = PromptPackage(
            package_version="1.0", compiler_version=COMPILER_VERSION, prompt_template_version=PROMPT_TEMPLATE_VERSION,
            provider_id=capabilities.provider_id, model_id=capabilities.model_id, capability_version=capabilities.capability_version,
            task_mode=request.mode, route=route, intent_id=raw["intent_id"], intent_revision_id=raw["revision_id"],
            intent_sha256=intent_hash, asset_snapshot_id=asset_snapshot.snapshot_id, asset_snapshot_version=asset_snapshot.version,
            asset_snapshot_sha256=snapshot_hash, positive_prompt=positive,
            negative_prompt=negative if capabilities.supports_negative_prompt else "",
            task_parameters=params, asset_bindings=refs,
            applied_director_fields=("participants", "blocking", "performances", "interactions", "prop_state_events", "camera", "beats", "constraints"),
            findings=tuple(findings))
        routes.append(RoutePlan(route=route, enabled=not blocking, reason="Compiled only; no generation job submitted." if not blocking else "Blocked by capability or asset findings.", prompt_package=package))
    if request.mode == "hybrid":
        routes.append(RoutePlan(route="animation_stage", enabled=request.include_animation_stage,
                                reason="Optional stage plan requested." if request.include_animation_stage else "Omitted; keyframe and video routes remain independent."))
    return DirectorExecutionPlan(plan=plan, routes=tuple(routes), findings=tuple(findings),
        requires_director_review=any(f.severity == "requires_director_review" for f in findings), compilation_blocked=blocking)
