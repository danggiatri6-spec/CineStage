"""Durable, server-authoritative approvals for composed first frames."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .first_frame_composer import FirstFrameReview, MultiReferenceFirstFrameComposer


class FirstFrameApprovalStore:
    """Persist immutable approval evidence; descriptors alone are never trusted."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        if self.database_path == ":memory:":
            raise ValueError("use a file-backed database for durable approval records")
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS first_frame_approvals (
                    review_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    episode_id TEXT NOT NULL,
                    shot_id TEXT NOT NULL,
                    artifact_sha256 TEXT NOT NULL,
                    artifact_uri TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    reference_id TEXT NOT NULL UNIQUE,
                    approval_token_sha256 TEXT NOT NULL UNIQUE,
                    reviewer_id TEXT NOT NULL,
                    approved_at TEXT NOT NULL,
                    source_reference_ids TEXT NOT NULL,
                    source_reference_hashes TEXT NOT NULL
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def approve(self, review: FirstFrameReview, *, reviewer_id: str,
                approved_at: str) -> dict[str, Any]:
        approved = MultiReferenceFirstFrameComposer.approve(
            review, reviewer_id=reviewer_id, approved_at=approved_at
        )
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        descriptor = approved.as_ltx_reference()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT 1 FROM first_frame_approvals WHERE review_id=?", (review.review_id,)
            ).fetchone()
            if existing:
                raise ValueError("review already has an immutable approval record")
            db.execute("""
                INSERT INTO first_frame_approvals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                approved.review_id, approved.project_id, approved.episode_id,
                approved.shot_id, approved.artifact.content_sha256,
                approved.artifact.uri, approved.artifact.mime_type,
                descriptor["reference_id"], token_hash, approved.reviewer_id,
                approved.approved_at,
                json.dumps(approved.source_reference_ids, separators=(",", ":")),
                json.dumps(approved.source_reference_hashes, separators=(",", ":")),
            ))
            db.commit()
        descriptor.update({
            "approval_token": token,
            "project_id": approved.project_id,
            "episode_id": approved.episode_id,
            "shot_id": approved.shot_id,
            "artifact_sha256": approved.artifact.content_sha256,
        })
        return descriptor

    def verify_descriptor(self, descriptor: dict[str, Any]) -> bool:
        """Verify the bearer token and every immutable binding against the DB."""
        token = descriptor.get("approval_token")
        if not isinstance(token, str) or not token:
            return False
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM first_frame_approvals WHERE review_id=?",
                (descriptor.get("review_id"),),
            ).fetchone()
        if row is None or not secrets.compare_digest(row["approval_token_sha256"], token_hash):
            return False
        expected = {
            "project_id": row["project_id"],
            "episode_id": row["episode_id"],
            "shot_id": row["shot_id"],
            "artifact_sha256": row["artifact_sha256"],
            "content_sha256": row["artifact_sha256"],
            "uri": row["artifact_uri"],
            "mime_type": row["mime_type"],
            "reference_id": row["reference_id"],
            "source_reference_ids": json.loads(row["source_reference_ids"]),
            "source_reference_hashes": json.loads(row["source_reference_hashes"]),
            "role": "composite_first_frame",
        }
        return all(descriptor.get(key) == value for key, value in expected.items())
