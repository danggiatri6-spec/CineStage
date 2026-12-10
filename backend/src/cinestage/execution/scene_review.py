"""Provider-neutral remote VLM continuity review hook.

This module contains no local model/runtime. Deployments inject a remote VLM
client and a project-authorized media URI resolver.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Protocol
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field


class ContinuityFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(pattern="^(character|scene|wardrobe|prop|style|temporal|other)$")
    severity: str = Field(pattern="^(info|warning|critical)$")
    summary: str = Field(min_length=1, max_length=1000)
    shot_ids: list[str] = Field(default_factory=list, max_length=100)
    confidence: float = Field(ge=0, le=1)
    evidence: str | None = Field(default=None, max_length=2000)


class ContinuityReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: str = Field(min_length=1, max_length=100)
    model_id: str = Field(min_length=1, max_length=200)
    findings: list[ContinuityFinding] = Field(default_factory=list, max_length=200)
    overall_assessment: str = Field(min_length=1, max_length=2000)
    review_timestamp: datetime


class RemoteVLMClient(Protocol):
    def review_image(
        self, *, image_uri: str, prompt: str, response_schema: dict[str, Any],
    ) -> dict[str, Any]: ...


_CONTINUITY_PROMPT = """Review this contact sheet as a continuity supervisor.
Compare only the supplied approved reference/context. Identify visible
inconsistencies in character identity, location/scene, wardrobe, props, visual
style and temporal continuity. Do not infer identity from real-world identity
or claim certainty when evidence is weak. Return structured findings with
category, severity, summary, shot_ids, confidence (0..1), evidence, and an
overall_assessment. Distinguish observable evidence from uncertainty. Do not
modify source assets or approve the take."""


def review_contact_sheet(
    *,
    image_uri: str,
    client: RemoteVLMClient,
    context: dict[str, Any],
    allowed_media_hosts: frozenset[str],
) -> ContinuityReview:
    """Call an injected remote VLM using a signed HTTPS image URI.

    Context should be assembled server-side from the immutable execution job,
    approved Asset Bible snapshot and shot manifests, never trusted from a
    standalone browser request.
    """
    parsed = urlparse(image_uri)
    allowed_hosts = {host.lower().rstrip(".") for host in allowed_media_hosts if isinstance(host, str)}
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment
            or parsed.hostname.lower().rstrip(".") not in allowed_hosts):
        raise ValueError("remote VLM image_uri must use an allow-listed HTTPS media host")
    if not isinstance(context, dict) or not context.get("project_id") or not context.get("shot_ids"):
        raise ValueError("server-resolved project_id and shot_ids are required")
    prompt = _CONTINUITY_PROMPT + "\nApproved continuity context:\n" + json.dumps(context, ensure_ascii=False, sort_keys=True)
    raw = client.review_image(
        image_uri=image_uri,
        prompt=prompt,
        response_schema=ContinuityReview.model_json_schema(),
    )
    if not isinstance(raw, dict):
        raise ValueError("remote VLM must return a structured JSON object")
    raw.setdefault("review_timestamp", datetime.now(timezone.utc))
    review = ContinuityReview.model_validate(raw)
    allowed_shots = set(context["shot_ids"])
    unknown_shots = {
        shot_id for finding in review.findings for shot_id in finding.shot_ids
        if shot_id not in allowed_shots
    }
    if unknown_shots:
        raise ValueError(
            "remote VLM returned findings for shots outside the reviewed contact sheet: "
            + ", ".join(sorted(unknown_shots))
        )
    return review


class ReviewDisposition(BaseModel):
    """Deterministic workflow gate; never grants final creative approval."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status: str = Field(pattern="^(no_detected_issues|review_required|generation_blocked)$")
    requires_creator_approval: bool = True
    retry_recommended: bool = False
    blocking_finding_count: int = Field(ge=0)
    review_finding_count: int = Field(ge=0)
    rationale: str = Field(min_length=1, max_length=2000)


def evaluate_continuity_review(
    review: ContinuityReview, *, blocking_confidence: float = 0.85,
) -> ReviewDisposition:
    """Apply a conservative gate to VLM findings without auto-approving a take.

    Critical findings above the threshold block progression. All other findings
    require creator review. An empty finding list means only that the VLM found
    no issue in the supplied evidence; it is not a quality or identity guarantee.
    """
    if not 0.0 <= blocking_confidence <= 1.0:
        raise ValueError("blocking_confidence must be between 0 and 1")
    blocking = [
        item for item in review.findings
        if item.severity == "critical" and item.confidence >= blocking_confidence
    ]
    review_items = [item for item in review.findings if item not in blocking]
    if blocking:
        return ReviewDisposition(
            status="generation_blocked", retry_recommended=True,
            blocking_finding_count=len(blocking),
            review_finding_count=len(review_items),
            rationale="High-confidence critical continuity findings must be corrected or explicitly overridden by an authorized creator.",
        )
    if review_items:
        return ReviewDisposition(
            status="review_required", retry_recommended=False,
            blocking_finding_count=0, review_finding_count=len(review_items),
            rationale="Continuity findings require creator review; the VLM cannot approve or silently alter a take.",
        )
    return ReviewDisposition(
        status="no_detected_issues", retry_recommended=False,
        blocking_finding_count=0, review_finding_count=0,
        rationale="No issue was detected in the supplied evidence. Creator approval is still required; absence of findings is not proof of continuity.",
    )
