"""Explicit, single-item media garbage collection orchestration.

This module exposes an opt-in operation only. It does not start workers,
schedule background tasks, or enable automatic/destructive GC at application
startup. The caller is responsible for deployment-level authorization.
"""
from __future__ import annotations

from dataclasses import dataclass
import secrets
from typing import Protocol

from .media import LocalAssetMediaStore


class MediaGCRepository(Protocol):
    def is_collectible_media_candidate(
        self, reference_id: str, *, grace_seconds: int = 86400,
    ) -> bool: ...

    def list_collectible_media_candidates(
        self, *, grace_seconds: int = 86400, limit: int = 100,
    ) -> list[dict[str, str]]: ...

    def claim_collectible_media_candidate(
        self, reference_id: str, *, claim_token: str,
        grace_seconds: int = 86400, lease_seconds: int = 300,
    ) -> bool: ...

    def authorize_media_gc_delete(
        self, reference_id: str, *, claim_token: str,
        lease_seconds: int = 300, grace_seconds: int = 86400,
    ) -> bool: ...

    def complete_media_gc_deletion(
        self, reference_id: str, *, claim_token: str,
        size_bytes: int, device: int, inode: int,
    ) -> bool: ...

    def release_media_gc_claim(self, reference_id: str, *, claim_token: str) -> bool: ...


@dataclass(frozen=True)
class MediaGCResult:
    reference_id: str
    status: str
    receipt_written: bool = False


class MediaGarbageCollector:
    """Run one explicitly requested digest collection; never starts itself."""

    def __init__(
        self,
        repository: MediaGCRepository,
        store: LocalAssetMediaStore,
        *,
        grace_seconds: int = 86400,
        lease_seconds: int = 300,
    ):
        if isinstance(grace_seconds, bool) or not isinstance(grace_seconds, int) or grace_seconds < 0:
            raise ValueError("grace_seconds must be a non-negative integer")
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 30 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be an integer between 30 and 3600")
        self.repository = repository
        self.store = store
        self.grace_seconds = grace_seconds
        self.lease_seconds = lease_seconds

    def preview(self, *, limit: int = 100) -> tuple[dict[str, str], ...]:
        """Return advisory candidates only; no claim or filesystem mutation."""
        return tuple(self.repository.list_collectible_media_candidates(
            grace_seconds=self.grace_seconds, limit=limit,
        ))

    def collect_one(self, reference_id: str, *, dry_run: bool = False) -> MediaGCResult:
        """Claim and collect one digest, reconciling a prior unlink crash safely."""
        if not self.repository.is_collectible_media_candidate(
            reference_id, grace_seconds=self.grace_seconds,
        ):
            return MediaGCResult(reference_id, "not_eligible")
        if dry_run:
            return MediaGCResult(reference_id, "would_collect")
        claim_token = secrets.token_urlsafe(32)
        if not self.repository.claim_collectible_media_candidate(
            reference_id, claim_token=claim_token,
            grace_seconds=self.grace_seconds, lease_seconds=self.lease_seconds,
        ):
            return MediaGCResult(reference_id, "claim_unavailable")

        try:
            receipt_written = self.store.delete_image_if_authorized(
                reference_id,
                deletion_check=lambda digest: self.repository.authorize_media_gc_delete(
                    digest, claim_token=claim_token,
                    lease_seconds=self.lease_seconds, grace_seconds=self.grace_seconds,
                ),
                deletion_complete=lambda digest, size, device, inode:
                    self.repository.complete_media_gc_deletion(
                        digest, claim_token=claim_token,
                        size_bytes=size, device=device, inode=inode,
                    ),
            )
            if receipt_written:
                return MediaGCResult(reference_id, "deleted_or_reconciled", True)
            self.repository.release_media_gc_claim(reference_id, claim_token=claim_token)
            return MediaGCResult(reference_id, "authorization_or_completion_failed")
        except Exception:
            # Best-effort release is token-scoped and cannot release a newer claim.
            self.repository.release_media_gc_claim(reference_id, claim_token=claim_token)
            raise
