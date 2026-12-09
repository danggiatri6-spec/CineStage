"""Machine-readable, evidence-backed knowledge of CelStudio operations.

Only operations exposed by the installed adapter and native action catalogue are
reported. This module never infers support or invents native verbs.
"""
from __future__ import annotations

from typing import Any


_OPERATION_SPECS = (
    {"id": "project.read", "method": "load_episode", "mode": "read",
     "purpose": "Read the effective native CelStudio Episode script and revision.",
     "requires": ["trusted_series_registration", "episode_id"]},
    {"id": "project.validate", "method": "validate", "mode": "read",
     "purpose": "Run CelStudio's native Script validator before applying edits.",
     "requires": ["trusted_project_root"]},
    {"id": "timeline.compile", "method": "compile_episode_timeline", "mode": "read",
     "purpose": "Compile an Episode through CelStudio and inspect its effective timeline.",
     "requires": ["episode_id"]},
    {"id": "timeline.patch", "method": "patch_episode_timeline", "mode": "write",
     "purpose": "Apply validated, revision-guarded native timeline operations.",
     "requires": ["episode_id", "expected_revision", "native_validation"],
     "operation_types": ["set_shot_duration", "reorder_shots", "add_action",
                         "update_action", "remove_action"]},
    {"id": "actions.catalogue", "method": "action_catalogue", "mode": "read",
     "purpose": "Read native verbs, channels, expressions and easing names.",
     "requires": ["native_runtime_catalogue"]},
    {"id": "render.frame", "method": "render_frame", "mode": "read",
     "purpose": "Render a frame using the native CelStudio Stage renderer.",
     "requires": ["native_renderer"]},
    {"id": "series.read", "method": "load_series", "mode": "read",
     "purpose": "Read the native CelStudio Series document and revision.",
     "requires": ["trusted_series_registration"]},
    {"id": "series.episodes.list", "method": "list_episodes", "mode": "read",
     "purpose": "List Episodes using CelStudio's native Series APIs.",
     "requires": ["trusted_series_registration"]},
    {"id": "series.episode.create", "method": "create_episode", "mode": "write",
     "purpose": "Create an Episode through CelStudio's native project API.",
     "requires": ["trusted_series_registration", "validated_episode_id"]},
    {"id": "library.catalogue", "method": "series_library_catalogue", "mode": "read",
     "purpose": "Search and filter the native shared Series asset library.",
     "requires": ["trusted_series_registration"]},
    {"id": "library.usage", "method": "series_library_usage", "mode": "read",
     "purpose": "Read CelStudio's authoritative cross-Episode asset usage map.",
     "requires": ["trusted_series_registration"]},
    {"id": "render.episode_frame", "method": "render_episode_frame", "mode": "read",
     "purpose": "Render an Episode frame using the native CelStudio Stage compositor.",
     "requires": ["trusted_series_registration", "native_renderer"]},
)


def build_celstudio_intelligence(adapter: Any) -> dict[str, Any]:
    """Return a runtime capability snapshot grounded in callable adapter APIs."""
    if adapter is None:
        raise ValueError("a configured CelStudio adapter is required")

    operations = [
        {**spec, "available": True}
        for spec in _OPERATION_SPECS
        if callable(getattr(adapter, spec["method"], None))
    ]

    catalogue = None
    catalogue_fn = getattr(adapter, "action_catalogue", None)
    if callable(catalogue_fn):
        try:
            value = catalogue_fn()
            catalogue = value if isinstance(value, dict) else {
                "available": False, "reason": "invalid_native_catalogue"
            }
        except Exception as exc:
            catalogue = {"available": False, "reason": type(exc).__name__}

    return {
        "schema_version": "cinestage.celstudio-intelligence.v1",
        "source": "configured_native_adapter",
        "runtime_catalogue": catalogue,
        "operations": operations,
        "execution_policy": {
            "unknown_operations": "reject",
            "writes_require_revision": True,
            "writes_require_native_validation": True,
            "ai_may_bypass_adapter": False,
            "unsupported_semantics": "report_finding_do_not_guess",
        },
        "limitations": [
            "This snapshot reports exposed adapter capabilities, not every capability in upstream source code.",
            "A callable adapter method does not prove that a particular project asset supports the requested operation.",
            "The native action catalogue is authoritative for verbs, channels, expressions and easing names.",
        ],
    }
