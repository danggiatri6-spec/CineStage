"""Compatibility exports for the authoritative scene continuity domain models.

The execution service owns the scene continuity contracts. The scenes package
re-exports them here so persistence and HTTP layers can depend on the scene
domain namespace without duplicating schemas or creating divergent models.
"""
from cinestage.execution.scene_continuity import (
    SceneEntity,
    ScenePackage,
    ScenePreflightResult,
    SceneReferenceAsset,
    SceneVersion,
    ShotSceneBinding,
    preflight_scene_binding,
)

__all__ = [
    "SceneEntity",
    "ScenePackage",
    "ScenePreflightResult",
    "SceneReferenceAsset",
    "SceneVersion",
    "ShotSceneBinding",
    "preflight_scene_binding",
]
