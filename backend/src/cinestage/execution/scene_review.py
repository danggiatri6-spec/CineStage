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
    return ContinuityReview.model_validate(raw)
