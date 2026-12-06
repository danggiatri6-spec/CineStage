"""Director Core public API."""

from .models import DirectorIntent
from .revisions import RevisionRecord, RevisionStore
from .validation import ValidationFinding, validate_director_intent


def parse_director_intent(data: dict) -> DirectorIntent:
    """Parse only after the published JSON Schema and semantic checks pass."""
    findings = validate_director_intent(data)
    if findings:
        summary = "; ".join(f"{item.code}: {item.message}" for item in findings)
        from .errors import DirectorIntentError
        raise DirectorIntentError(summary)
    return DirectorIntent.model_validate(data)


__all__ = [
    "DirectorIntent",
    "RevisionRecord",
    "RevisionStore",
    "ValidationFinding",
    "parse_director_intent",
    "validate_director_intent",
]
