"""Fail-closed negotiation of shot controls against a model's declared capabilities.

This layer does not infer support from a provider name or model family. A control is
supported only when the model's versioned capability declaration says so.
"""
from __future__ import annotations

from dataclasses import dataclass

from cinestage.director.compiler_models import ProviderCapabilities
from .control_manifest import ShotControlManifest


@dataclass(frozen=True, slots=True)
class CapabilityDecision:
    provider_id: str
    model_id: str
    capability_version: str
    accepted: bool
    supported_controls: tuple[str, ...]
    omitted_optional_controls: tuple[str, ...]
    unsupported_required_controls: tuple[str, ...]
    findings: tuple[str, ...]


def _requested_controls(manifest: ShotControlManifest) -> set[str]:
    controls = set(manifest.required_controls)
    role_controls = {
        "character": "character_reference",
        "scene": "scene_reference",
        "wardrobe": "wardrobe_reference",
        "prop": "prop_reference",
        "style": "style_reference",
        "first_frame": "first_frame",
        "last_frame": "last_frame",
    }
    for reference in manifest.references:
        controls.add(role_controls[reference.role])
    if manifest.motion.source_asset_id:
        controls.add("motion_reference_video")
    if manifest.camera.shot_size:
        controls.add("camera_shot_size")
    if manifest.camera.movement and manifest.camera.movement != "static":
        controls.add("camera_movement")
    if manifest.camera.lens_mm is not None:
        controls.add("lens_mm")
    if manifest.negative_prompt.strip():
        controls.add("negative_prompt")
    actor_ids = {
        reference.actor_id for reference in manifest.references
        if reference.role == "character" and reference.actor_id
    }
    if len(actor_ids) > 1:
        controls.add("multi_character")
    return controls


def negotiate_shot_controls(
    manifest: ShotControlManifest,
    capabilities: ProviderCapabilities,
) -> CapabilityDecision:
    """Return an auditable decision; never silently downgrade a required control."""
    if not isinstance(manifest, ShotControlManifest):
        raise TypeError("manifest must be a ShotControlManifest")
    if not isinstance(capabilities, ProviderCapabilities):
        raise TypeError("capabilities must be a ProviderCapabilities declaration")

    requested = _requested_controls(manifest)
    declared = set(capabilities.supported_fields)
    supported = requested & declared
    unsupported = requested - declared

    findings: list[str] = []
    if "supported_modes" not in capabilities.model_fields_set or "video" not in capabilities.supported_modes:
        unsupported.add("video_generation")
        findings.append("model does not explicitly declare video mode support")
    if capabilities.max_duration_seconds is None:
        unsupported.add("duration_seconds")
        findings.append("model has no declared maximum duration")
    elif manifest.duration_seconds > capabilities.max_duration_seconds:
        unsupported.add("duration_seconds")
        findings.append("shot duration exceeds the declared model maximum")
    if capabilities.min_duration_seconds is not None and manifest.duration_seconds < capabilities.min_duration_seconds:
        unsupported.add("duration_seconds")
        findings.append("shot duration is below the declared model minimum")
    if not capabilities.supported_fps or not any(
        abs(manifest.camera.frame_rate - fps) < 1e-6 for fps in capabilities.supported_fps
    ):
        unsupported.add("frame_rate")
        findings.append("frame rate is not explicitly declared as supported")
    if not capabilities.supported_aspect_ratios or manifest.camera.aspect_ratio not in capabilities.supported_aspect_ratios:
        unsupported.add("aspect_ratio")
        findings.append("aspect ratio is not explicitly declared as supported")
    if manifest.references and capabilities.max_reference_images is None:
        unsupported.add("reference_count")
        findings.append("model has no declared reference-image limit")
    elif capabilities.max_reference_images is not None and len(manifest.references) > capabilities.max_reference_images:
        unsupported.add("reference_count")
        findings.append("reference count exceeds the model's declared maximum")

    # A field becomes required either because the creative brief explicitly marks it
    # required, or because the manifest contains it as a concrete request.
    required = set(manifest.required_controls)
    # These are execution constraints, not optional creative embellishments: a
    # provider that cannot meet them cannot render this shot as requested.
    required.update({"video_generation", "duration_seconds", "frame_rate", "aspect_ratio", "reference_count"})
    required_unsupported = tuple(sorted(unsupported & required))
    optional_omitted = tuple(sorted(unsupported - required))
    findings.extend(f"optional control omitted: {name}" for name in optional_omitted)
    findings.extend(f"required control unsupported: {name}" for name in required_unsupported)

    return CapabilityDecision(
        provider_id=capabilities.provider_id,
        model_id=capabilities.model_id,
        capability_version=capabilities.capability_version,
        accepted=not required_unsupported,
        supported_controls=tuple(sorted(supported)),
        omitted_optional_controls=optional_omitted,
        unsupported_required_controls=required_unsupported,
        findings=tuple(findings),
    )
