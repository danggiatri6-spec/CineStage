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


_CREATE_TABLE = """
CREATE TABLE {table} (
    tenant_id TEXT NOT NULL,
    review_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    episode_id TEXT NOT NULL,
    shot_id TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    artifact_uri TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    reference_id TEXT NOT NULL,
    approval_token_sha256 TEXT NOT NULL UNIQUE,
    reviewer_id TEXT NOT NULL,
    approved_at TEXT NOT NULL,
    source_reference_ids TEXT NOT NULL,
    source_reference_hashes TEXT NOT NULL,
    PRIMARY KEY (tenant_id, review_id),
    UNIQUE (tenant_id, reference_id)
)
"""


class FirstFrameApprovalStore:
    """Persist immutable approval evidence; descriptors alone are never trusted."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        if self.database_path == ":memory:":
            raise ValueError("use a file-backed database for durable approval records")
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            if not self._table_exists(db):
                db.execute(_CREATE_TABLE.format(table="first_frame_approvals"))
            self._migrate_global_reference_uniqueness(db)

            db.execute("""
                CREATE TABLE IF NOT EXISTS first_frame_reviews (
                    tenant_id TEXT NOT NULL,
                    review_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    episode_id TEXT NOT NULL,
                    shot_id TEXT NOT NULL,
                    review_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending_review', 'approved')),
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, review_id)
                )
            """)

    @staticmethod
    def _table_exists(db: sqlite3.Connection) -> bool:
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='first_frame_approvals'"
        ).fetchone() is not None

    def _migrate_global_reference_uniqueness(self, db: sqlite3.Connection) -> None:
        row = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='first_frame_approvals'"
        ).fetchone()
        if row is None or "reference_id TEXT NOT NULL UNIQUE" not in (row["sql"] or ""):
            return
        db.execute("BEGIN IMMEDIATE")
        db.execute(_CREATE_TABLE.format(table="first_frame_approvals_new"))
        columns = (
            "tenant_id, review_id, project_id, episode_id, shot_id, artifact_sha256, "
            "artifact_uri, mime_type, reference_id, approval_token_sha256, reviewer_id, "
            "approved_at, source_reference_ids, source_reference_hashes"
        )
        db.execute(
            f"INSERT INTO first_frame_approvals_new ({columns}) "
            f"SELECT {columns} FROM first_frame_approvals"
        )
        db.execute("DROP TABLE first_frame_approvals")
        db.execute("ALTER TABLE first_frame_approvals_new RENAME TO first_frame_approvals")
        db.commit()

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db


    def save_pending_review(self, review: FirstFrameReview, *, tenant_id: str, created_at: str) -> None:
        """Persist a review before returning it to the client; tenant/project scoped."""
        if not tenant_id or not tenant_id.strip():
            raise ValueError("tenant_id is required")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                INSERT INTO first_frame_reviews
                (tenant_id, review_id, project_id, episode_id, shot_id, review_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending_review', ?)
            """, (
                tenant_id, review.review_id, review.project_id, review.episode_id,
                review.shot_id, review.model_dump_json(), created_at,
            ))
            db.commit()

    def get_review(self, *, tenant_id: str, review_id: str) -> FirstFrameReview | None:
        """Return the review in its current durable state, including approved reviews."""
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT review_json, status FROM first_frame_reviews
                WHERE tenant_id=? AND review_id=?
            """, (tenant_id, review_id)).fetchone()
        if row is None:
            return None
        review = FirstFrameReview.model_validate_json(row["review_json"])
        return review.model_copy(update={"status": row["status"]})

    def get_pending_review(self, *, tenant_id: str, review_id: str) -> FirstFrameReview | None:
        review = self.get_review(tenant_id=tenant_id, review_id=review_id)
        if review is None or review.status != "pending_review":
            return None
        return review

    def approve(self, review: FirstFrameReview, *, tenant_id: str, reviewer_id: str,
                approved_at: str) -> dict[str, Any]:
        if not tenant_id or not tenant_id.strip():
            raise ValueError("tenant_id is required")
        approved = MultiReferenceFirstFrameComposer.approve(
            review, reviewer_id=reviewer_id, approved_at=approved_at
        )
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        descriptor = approved.as_ltx_reference()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute(
                "SELECT status FROM first_frame_reviews WHERE tenant_id=? AND review_id=?",
                (tenant_id, review.review_id),
            ).fetchone()
            if pending is not None and pending["status"] != "pending_review":
                raise ValueError("review is no longer pending approval")
            existing = db.execute(
                "SELECT 1 FROM first_frame_approvals WHERE tenant_id=? AND review_id=?",
                (tenant_id, review.review_id)
            ).fetchone()
            if existing:
                raise ValueError("review already has an immutable approval record")
            db.execute("""
                INSERT INTO first_frame_approvals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                tenant_id, approved.review_id, approved.project_id, approved.episode_id,
                approved.shot_id, approved.artifact.content_sha256,
                approved.artifact.uri, approved.artifact.mime_type,
                descriptor["reference_id"], token_hash, approved.reviewer_id,
                approved.approved_at,
                json.dumps(approved.source_reference_ids, separators=(",", ":")),
                json.dumps(approved.source_reference_hashes, separators=(",", ":")),
            ))
            if pending is not None:
                db.execute(
                    "UPDATE first_frame_reviews SET status='approved' WHERE tenant_id=? AND review_id=?",
                    (tenant_id, review.review_id),
                )
            db.commit()
        descriptor.update({
            "approval_token": token,
            "tenant_id": tenant_id,
            "project_id": approved.project_id,
            "episode_id": approved.episode_id,
            "shot_id": approved.shot_id,
            "artifact_sha256": approved.artifact.content_sha256,
        })
        return descriptor

    def get_approved_reference(self, *, tenant_id: str, project_id: str, review_id: str) -> dict[str, Any] | None:
        """Return a non-secret, DB-backed reference descriptor for an approved frame."""
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM first_frame_approvals WHERE tenant_id=? AND project_id=? AND review_id=?",
                (tenant_id, project_id, review_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "tenant_id": row["tenant_id"], "project_id": row["project_id"],
            "episode_id": row["episode_id"], "shot_id": row["shot_id"],
            "review_id": row["review_id"], "reference_id": row["reference_id"],
            "uri": row["artifact_uri"], "mime_type": row["mime_type"],
            "content_sha256": row["artifact_sha256"],
            "artifact_sha256": row["artifact_sha256"],
            "source_reference_ids": json.loads(row["source_reference_ids"]),
            "source_reference_hashes": json.loads(row["source_reference_hashes"]),
            "role": "composite_first_frame", "approved": True,
            "reviewer_id": row["reviewer_id"], "approved_at": row["approved_at"],
        }

    def verify_approved_reference(self, descriptor: dict[str, Any]) -> bool:
        """Verify an internal reference descriptor against immutable approval evidence."""
        tenant_id, project_id, review_id = (
            descriptor.get("tenant_id"), descriptor.get("project_id"), descriptor.get("review_id")
        )
        if not all(isinstance(value, str) and value for value in (tenant_id, project_id, review_id)):
            return False
        expected = self.get_approved_reference(
            tenant_id=tenant_id, project_id=project_id, review_id=review_id
        )
        if expected is None:
            return False
        return all(descriptor.get(key) == value for key, value in expected.items())

    def verify_descriptor(self, descriptor: dict[str, Any]) -> bool:
        """Verify the bearer token and every immutable binding against the DB."""
        token = descriptor.get("approval_token")
        if not isinstance(token, str) or not token:
            return False
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM first_frame_approvals WHERE tenant_id=? AND review_id=?",
                (descriptor.get("tenant_id"), descriptor.get("review_id")),
            ).fetchone()
        if row is None or not secrets.compare_digest(row["approval_token_sha256"], token_hash):
            return False
        expected = {
            "tenant_id": row["tenant_id"],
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
