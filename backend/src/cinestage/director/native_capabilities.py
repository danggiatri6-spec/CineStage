"""Runtime-derived capability manifest for AI-to-CelStudio operation planning."""
from __future__ import annotations

from typing import Any


def build_native_capability_manifest(adapter: Any) -> dict[str, Any]:
    """Describe only operations and catalogue entries exposed by the installed adapter.

    This intentionally avoids a second, manually maintained list of CelStudio
    verbs. The returned manifest is informational; actual execution must still
    pass through adapter validation and revision-checked save methods.
    """
    required = ("load_episode", "save_episode", "validate", "compile_episode_timeline",
                "patch_episode_timeline", "action_catalogue")
    available = {
        name: callable(getattr(adapter, name, None))
        for name in required
    }
    catalogue: dict[str, Any] = {}
    if available["action_catalogue"]:
        catalogue = adapter.action_catalogue()
        if not isinstance(catalogue, dict):
            raise TypeError("native CelStudio action catalogue must be an object")
    return {
        "schema_version": 1,
        "runtime": "celstudio",
        "capabilities": available,
        "catalogue": {
            "verbs": sorted(catalogue.get("verbs", {}).keys())
                if isinstance(catalogue.get("verbs"), dict) else [],
            "channels": sorted(catalogue.get("channels", {}).keys())
                if isinstance(catalogue.get("channels"), dict) else [],
            "expressions": list(catalogue.get("expressions", []))
                if isinstance(catalogue.get("expressions"), list) else [],
            "eases": list(catalogue.get("eases", []))
                if isinstance(catalogue.get("eases"), list) else [],
        },
        "execution_policy": {
            "preview_is_read_only": True,
            "apply_requires_expected_revision": True,
            "script_source_of_truth": True,
            "native_validation_before_save": True,
        },
    }
