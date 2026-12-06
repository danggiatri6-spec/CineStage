"""Lossless boundary around a native CelStudio project document.

This module deliberately does not reimplement CelStudio project parsing or
compilation. It keeps the upstream document intact and stores CineStage data
in a namespaced extension envelope until a version-specific native adapter is
available. Unknown upstream fields are preserved on round-trip.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any, Mapping


class CelStudioCompatibilityError(ValueError):
    """Raised when a native project cannot be safely identified."""


@dataclass(frozen=True, slots=True)
class CelStudioProjectEnvelope:
    project: dict[str, Any]
    extension: dict[str, Any]
    content_sha256: str

    def to_document(self) -> dict[str, Any]:
        """Return a lossless native document with CineStage metadata namespaced."""
        document = dict(self.project)
        document["cinestage"] = dict(self.extension)
        return document


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_native_project(
    document: Mapping[str, Any], *, extension: Mapping[str, Any] | None = None
) -> CelStudioProjectEnvelope:
    """Wrap an existing CelStudio project without translating its native schema.

    The adapter accepts a mapping only when it has a recognizable project
    identity or native project payload. It intentionally avoids guessing at
    undocumented schema versions or rewriting script/film structures.
    """
    if not isinstance(document, Mapping):
        raise CelStudioCompatibilityError("CelStudio project must be a JSON object")
    native = dict(document)
    embedded = native.pop("cinestage", {})
    if not any(key in native for key in ("project_id", "id", "script", "scenes", "series")):
        raise CelStudioCompatibilityError(
            "unrecognized CelStudio project: expected project identity or native script/scene data"
        )
    if embedded is not None and not isinstance(embedded, Mapping):
        raise CelStudioCompatibilityError("project.cinestage extension must be a JSON object")
    merged_extension = dict(embedded or {})
    if extension:
        merged_extension.update(dict(extension))
    digest = sha256(_canonical_json(native).encode("utf-8")).hexdigest()
    return CelStudioProjectEnvelope(native, merged_extension, digest)


def attach_extension(
    envelope: CelStudioProjectEnvelope, *, namespace: str, payload: Mapping[str, Any]
) -> CelStudioProjectEnvelope:
    """Attach/replace one namespaced CineStage extension without touching native data."""
    if not namespace or namespace.strip() != namespace or "." in namespace:
        raise CelStudioCompatibilityError("extension namespace must be a non-empty simple name")
    extensions = dict(envelope.extension)
    extensions[namespace] = dict(payload)
    return CelStudioProjectEnvelope(envelope.project, extensions, envelope.content_sha256)


def verify_native_unchanged(envelope: CelStudioProjectEnvelope) -> bool:
    """Check that the native payload still matches the original content digest."""
    return sha256(_canonical_json(envelope.project).encode("utf-8")).hexdigest() == envelope.content_sha256
