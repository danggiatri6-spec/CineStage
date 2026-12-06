"""Stable Director Intent v1 enumerations."""

from enum import StrEnum


class IntentStatus(StrEnum):
    DRAFT = "draft"
    PROPOSED = "proposed"
    REVIEW_REQUIRED = "review_required"
    APPROVED = "approved"
    LOCKED = "locked"
    SUPERSEDED = "superseded"


class ValidationStatus(StrEnum):
    PASSED = "passed"
    WARNINGS = "warnings"
    FAILED = "failed"
    NOT_RUN = "not_run"


class FindingSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
