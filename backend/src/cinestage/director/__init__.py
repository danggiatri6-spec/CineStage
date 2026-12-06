"""Director Core public API."""
from .models import DirectorIntent
from .revisions import RevisionChange, RevisionRecord, RevisionStore
from .validation import ValidationFinding, validate_director_intent
from .plan_compiler import DirectorPlanCompilationError, compile_director_plan
from .continuity import ContinuityFinding, validate_film_continuity
from .asset_continuity import (AssetContinuityFinding, AssetContinuitySnapshot, CharacterAssetState, SceneAssetState, validate_asset_continuity)

def parse_director_intent(data: dict) -> DirectorIntent:
    """Parse only after the published JSON Schema and semantic checks pass."""
    findings = validate_director_intent(data)
    if findings:
        summary = "; ".join(f"{item.code}: {item.message}" for item in findings)
        from .errors import DirectorIntentError
        raise DirectorIntentError(summary)
    return DirectorIntent.model_validate(data)

__all__ = [
    "DirectorIntent", "RevisionChange", "RevisionRecord", "RevisionStore",
    "ValidationFinding", "parse_director_intent", "validate_director_intent",
    "DirectorPlanCompilationError", "compile_director_plan",
    "ContinuityFinding", "validate_film_continuity",
    "AssetContinuityFinding", "AssetContinuitySnapshot", "CharacterAssetState",
    "SceneAssetState", "validate_asset_continuity",
]
