"""Review-gated multi-reference first-frame composition.

This module defines a provider-neutral contract. It does not fabricate images or
assume a particular image-generation vendor. A configured renderer must produce
one composited frame; a human must approve it before it can enter video generation.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


_SHA256 = re.compile(r"^[a-f0-9]{64}$")


class FrameModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FrameReference(FrameModel):
    reference_id: str = Field(min_length=1)
    asset_id: str = Field(min_length=1)
    asset_version_id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    content_sha256: str
    uri: str = Field(min_length=1)
    approved: bool

    @model_validator(mode="after")
    def validate_reference(self):
        from urllib.parse import urlparse
        parsed = urlparse(self.uri)
        if not _SHA256.fullmatch(self.content_sha256):
            raise ValueError("reference requires a lowercase SHA-256")
        if not self.approved:
            raise ValueError("only approved asset references can be composed")
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("reference URI must be HTTPS without embedded credentials")
        return self


class FirstFrameRequest(FrameModel):
    project_id: str = Field(min_length=1)
    episode_id: str = Field(min_length=1)
    shot_id: str = Field(min_length=1)
    references: tuple[FrameReference, ...] = Field(min_length=2)
    composition_instruction: str = Field(min_length=1, max_length=8000)
    locked_facts: tuple[str, ...] = ()
    forbidden_changes: tuple[str, ...] = ()
    aspect_ratio: str = "16:9"
    width: int = Field(default=1280, ge=256, le=4096)
    height: int = Field(default=720, ge=256, le=4096)

    @model_validator(mode="after")
    def validate_references(self):
        ids = [item.reference_id for item in self.references]
        if len(ids) != len(set(ids)):
            raise ValueError("reference_id values must be unique")
        if len(self.locked_facts) != len(set(self.locked_facts)):
            raise ValueError("locked_facts must be unique")
        return self


class CompositeArtifact(FrameModel):
    uri: str = Field(min_length=1)
    content_sha256: str
    mime_type: str
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    renderer_id: str = Field(min_length=1)
    renderer_version: str = Field(min_length=1)
    workflow_version: str = Field(min_length=1)
    source_reference_ids: tuple[str, ...]
    source_reference_hashes: tuple[str, ...]

    @model_validator(mode="after")
    def validate_artifact(self):
        from urllib.parse import urlparse
        parsed = urlparse(self.uri)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("composite frame URI must be HTTPS without embedded credentials")
        if not _SHA256.fullmatch(self.content_sha256):
            raise ValueError("composite frame requires a lowercase SHA-256")
        if self.mime_type not in {"image/png", "image/jpeg", "image/webp"}:
            raise ValueError("unsupported composite image MIME type")
        if len(self.source_reference_ids) != len(set(self.source_reference_ids)):
            raise ValueError("composite provenance contains duplicate source references")
        if len(self.source_reference_ids) != len(self.source_reference_hashes):
            raise ValueError("composite provenance IDs and hashes must align")
        if any(not _SHA256.fullmatch(value) for value in self.source_reference_hashes):
            raise ValueError("composite provenance contains an invalid source hash")
        return self


class FirstFrameReview(FrameModel):
    review_id: str = Field(min_length=1)
    project_id: str
    episode_id: str
    shot_id: str
    artifact: CompositeArtifact
    source_reference_ids: tuple[str, ...]
    source_reference_hashes: tuple[str, ...]
    composition_instruction: str
    locked_facts: tuple[str, ...]
    forbidden_changes: tuple[str, ...]
    status: str = "pending_review"


class ApprovedFirstFrame(FrameModel):
    review_id: str
    project_id: str
    episode_id: str
    shot_id: str
    artifact: CompositeArtifact
    source_reference_ids: tuple[str, ...]
    source_reference_hashes: tuple[str, ...]
    reviewer_id: str = Field(min_length=1)
    approved_at: str = Field(min_length=1)

    def as_ltx_reference(self) -> dict:
        """Return one approved, content-addressed first-frame input for LTX."""
        reference_id = f"composite:{self.artifact.content_sha256}"
        return {
            "reference_id": reference_id,
            "uri": self.artifact.uri,
            "content_sha256": self.artifact.content_sha256,
            "mime_type": self.artifact.mime_type,
            "approved": True,
            "role": "composite_first_frame",
            "review_id": self.review_id,
            "source_reference_ids": list(self.source_reference_ids),
            "source_reference_hashes": list(self.source_reference_hashes),
        }


class FirstFrameRenderer(Protocol):
    renderer_id: str
    renderer_version: str
    workflow_version: str

    def render(self, request: FirstFrameRequest) -> CompositeArtifact: ...


class MultiReferenceFirstFrameComposer:
    """Compose one frame, preserve provenance, and require explicit creator approval."""

    def __init__(self, renderer: FirstFrameRenderer):
        self.renderer = renderer

    def prepare(self, request: FirstFrameRequest, *, review_id: str) -> FirstFrameReview:
        if not review_id.strip():
            raise ValueError("review_id is required")
        artifact = self.renderer.render(request)
        expected_ids = tuple(item.reference_id for item in request.references)
        expected_hashes = tuple(item.content_sha256 for item in request.references)
        if artifact.renderer_id != self.renderer.renderer_id:
            raise ValueError("renderer identity mismatch")
        if artifact.renderer_version != self.renderer.renderer_version:
            raise ValueError("renderer version mismatch")
        if artifact.workflow_version != self.renderer.workflow_version:
            raise ValueError("renderer workflow version mismatch")
        if artifact.source_reference_ids != expected_ids:
            raise ValueError("composite provenance does not match the requested references")
        if artifact.source_reference_hashes != expected_hashes:
            raise ValueError("composite provenance hashes do not match the pinned source assets")
        if (artifact.width, artifact.height) != (request.width, request.height):
            raise ValueError("renderer output dimensions do not match the requested canvas")
        return FirstFrameReview(
            review_id=review_id, project_id=request.project_id,
            episode_id=request.episode_id, shot_id=request.shot_id,
            artifact=artifact, source_reference_ids=expected_ids,
            source_reference_hashes=expected_hashes,
            composition_instruction=request.composition_instruction,
            locked_facts=request.locked_facts,
            forbidden_changes=request.forbidden_changes,
        )

    @staticmethod
    def approve(review: FirstFrameReview, *, reviewer_id: str, approved_at: str) -> ApprovedFirstFrame:
        if review.status != "pending_review":
            raise ValueError("only pending first-frame reviews can be approved")
        if not reviewer_id.strip() or not approved_at.strip():
            raise ValueError("reviewer identity and approval timestamp are required")
        try:
            timestamp = datetime.fromisoformat(approved_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("approval timestamp must be ISO-8601") from exc
        if timestamp.tzinfo is None:
            raise ValueError("approval timestamp must include a timezone")
        return ApprovedFirstFrame(
            review_id=review.review_id, project_id=review.project_id,
            episode_id=review.episode_id, shot_id=review.shot_id,
            artifact=review.artifact,
            source_reference_ids=review.source_reference_ids,
            source_reference_hashes=review.source_reference_hashes,
            reviewer_id=reviewer_id, approved_at=approved_at,
        )
