"""Provider-facing media resolution contract.

Asset Bible stores logical content-addressed IDs, never public URLs. A deployment
injects a resolver that verifies project ownership/approval and creates short-lived
provider-accessible HTTPS URLs or vendor upload references at execution time.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class ProviderMediaReference:
    reference_id: str
    uri: str
    mime_type: str
    content_sha256: str
    expires_at: datetime


class ProviderMediaResolver(Protocol):
    def resolve(
        self, *, reference_id: str, tenant_id: str, project_id: str,
        asset_snapshot_id: str, asset_snapshot_version: str, asset_snapshot_sha256: str,
    ) -> ProviderMediaReference: ...
