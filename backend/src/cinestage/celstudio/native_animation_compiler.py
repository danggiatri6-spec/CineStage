"""Compile approved Director Plans into CelStudio's native 2D/2.5D Script.

This deliberately reuses the existing calibrated Director -> CelStudio bridge.
It does not invent native verbs, mutate a project, save files, or invoke AI providers.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cinestage.celstudio.director_bridge import (
    CelStudioDirectorMapping,
    DirectorBridgeResult,
    compile_director_to_celstudio_script,
)
from cinestage.director.compiler_models import DirectorPlan


@dataclass(frozen=True, slots=True)
class NativeAnimationCompilation:
    """A proposed native Script patch plus explicit capability/review findings."""

    script: dict[str, Any]
    findings: tuple[dict[str, Any], ...]
    shot_id: str
    action_count: int
    validated_by_native_runtime: bool


class NativeAnimationCompiler:
    """Translate a typed DirectorPlan into a native CelStudio shot.

    Mapping is conservative: actor-to-character bindings and stage projection are
    explicit inputs; the bridge reports unsupported 3D semantics instead of guessing.
    """

    def compile(
        self,
        plan: DirectorPlan,
        base_script: dict[str, Any],
        mapping: CelStudioDirectorMapping,
        *,
        native_adapter: Any | None = None,
        project_root: Any | None = None,
    ) -> NativeAnimationCompilation:
        if not isinstance(plan, DirectorPlan):
            raise TypeError("plan must be a validated DirectorPlan")
        if plan.task_mode not in {"keyframe", "hybrid"}:
            raise ValueError("native animation route requires keyframe or hybrid task_mode")
        if not isinstance(base_script, dict):
            raise TypeError("base_script must be a CelStudio Script object")
        if not isinstance(base_script.get("shots"), list):
            raise ValueError("base_script must contain a shots array")
        if (native_adapter is None) != (project_root is None):
            raise ValueError("native_adapter and project_root must be supplied together")

        result: DirectorBridgeResult = compile_director_to_celstudio_script(
            plan,
            base_script,
            mapping,
            native_adapter=native_adapter,
            project_root=project_root,
        )
        findings = list(result.findings)
        shot_id = plan.shot_id or plan.scene_id or "director-shot"
        shot = next((item for item in result.script["shots"] if item.get("id") == shot_id), None)
        if shot is None:
            raise RuntimeError("CelStudio bridge did not emit the requested shot")

        # When the pinned runtime is available, verify generated verbs against its
        # authoritative catalogue and validate the complete proposed Script.
        validated = False
        if native_adapter is not None:
            catalogue = native_adapter.action_catalogue()
            verbs = catalogue.get("verbs", {})
            for index, action in enumerate(shot.get("actions", [])):
                verb = action.get("do")
                if verb not in verbs:
                    findings.append({
                        "code": "celstudio.native_verb_unavailable",
                        "severity": "requires_director_review",
                        "path": f"shots.{shot_id}.actions[{index}].do",
                        "message": f"Native runtime catalogue does not expose verb '{verb}'.",
                    })
            diagnostics = native_adapter.validate(project_root, result.script)
            if diagnostics:
                for index, diagnostic in enumerate(diagnostics):
                    findings.append({
                        "code": "celstudio.native_script_validation_failed",
                        "severity": "requires_director_review",
                        "path": f"script.validation[{index}]",
                        "message": str(diagnostic),
                    })
            else:
                validated = True

        return NativeAnimationCompilation(
            script=result.script,
            findings=tuple(findings),
            shot_id=shot_id,
            action_count=len(shot.get("actions", [])),
            validated_by_native_runtime=validated,
        )
