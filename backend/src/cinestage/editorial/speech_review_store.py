"""Server-authoritative review ledger for immutable speech takes.

Client-supplied review_status is never trusted. Registration always resets a take
to needs_review; only an authenticated reviewer can advance its stored state.
"""
from __future__ import annotations

from contextlib import closing
import sqlite3
from pathlib import Path
from typing import Literal

from cinestage.editorial.dialogue import SpeechTake, TakeReviewStatus


class SpeechReviewConflict(RuntimeError):
    """A take revision or review transition is stale or invalid."""


class SpeechReviewNotFound(KeyError):
    """No take exists in the authenticated tenant/project scope."""


class SQLiteSpeechReviewStore:
    """Local single-host authoritative ledger; cloud requires shared transactional storage."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS speech_take_reviews (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    take_id TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    take_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('needs_review','approved','rejected')),
                    revision INTEGER NOT NULL,
                    reviewer_user_id TEXT,
                    review_note TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(tenant_id, project_id, take_id)
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def register(self, take: SpeechTake, *, tenant_id: str, project_id: str) -> dict:
        if not tenant_id.strip() or not project_id.strip():
            raise ValueError("tenant_id and project_id must not be blank")
        # Always discard any client-supplied APPROVED/REJECTED value.
        canonical = take.model_copy(update={"review_status": TakeReviewStatus.NEEDS_REVIEW})
        payload = canonical.model_dump_json()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM speech_take_reviews WHERE tenant_id=? AND project_id=? AND take_id=?",
                (tenant_id, project_id, canonical.take_id),
            ).fetchone()
            if row:
                if row["content_sha256"] != canonical.content_sha256:
                    db.rollback()
                    raise SpeechReviewConflict("take_id is already registered with different content")
                db.commit()
                return self._record(row)
            db.execute(
                """INSERT INTO speech_take_reviews
                (tenant_id,project_id,take_id,content_sha256,take_json,status,revision)
                VALUES(?,?,?,?,?,'needs_review',1)""",
                (tenant_id, project_id, canonical.take_id, canonical.content_sha256, payload),
            )
            row = db.execute(
                "SELECT * FROM speech_take_reviews WHERE tenant_id=? AND project_id=? AND take_id=?",
                (tenant_id, project_id, canonical.take_id),
            ).fetchone()
            db.commit()
            return self._record(row)

    def review(self, take_id: str, *, tenant_id: str, project_id: str,
               reviewer_user_id: str, decision: Literal["approved", "rejected"],
               expected_revision: int, note: str | None = None) -> dict:
        if decision not in {"approved", "rejected"}:
            raise ValueError("review decision must be approved or rejected")
        if not reviewer_user_id.strip():
            raise ValueError("reviewer_user_id must not be blank")
        if isinstance(expected_revision, bool) or expected_revision < 1:
            raise ValueError("expected_revision must be a positive integer")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM speech_take_reviews WHERE tenant_id=? AND project_id=? AND take_id=?",
                (tenant_id, project_id, take_id),
            ).fetchone()
            if row is None:
                db.rollback()
                raise SpeechReviewNotFound(take_id)
            if row["revision"] != expected_revision or row["status"] != "needs_review":
                db.rollback()
                raise SpeechReviewConflict("take review revision conflict or take is no longer reviewable")
            db.execute(
                """UPDATE speech_take_reviews SET status=?, revision=revision+1,
                reviewer_user_id=?, review_note=?, updated_at=CURRENT_TIMESTAMP
                WHERE tenant_id=? AND project_id=? AND take_id=? AND revision=? AND status='needs_review'""",
                (decision, reviewer_user_id, (note or "")[:2000], tenant_id, project_id, take_id, expected_revision),
            )
            updated = db.execute(
                "SELECT * FROM speech_take_reviews WHERE tenant_id=? AND project_id=? AND take_id=?",
                (tenant_id, project_id, take_id),
            ).fetchone()
            db.commit()
            return self._record(updated)

    def get(self, take_id: str, *, tenant_id: str, project_id: str) -> dict:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM speech_take_reviews WHERE tenant_id=? AND project_id=? AND take_id=?",
                (tenant_id, project_id, take_id),
            ).fetchone()
        if row is None:
            raise SpeechReviewNotFound(take_id)
        return self._record(row)

    def get_approved_take(self, take_id: str, *, tenant_id: str, project_id: str) -> SpeechTake:
        record = self.get(take_id, tenant_id=tenant_id, project_id=project_id)
        if record["status"] != "approved":
            raise SpeechReviewConflict("speech take has not been approved by an authorized reviewer")
        take = record["take"]
        return take.model_copy(update={"review_status": TakeReviewStatus.APPROVED})

    @staticmethod
    def _record(row) -> dict:
        status = row["status"]
        review_status = TakeReviewStatus(status)
        take = SpeechTake.model_validate_json(row["take_json"]).model_copy(
            update={"review_status": review_status}
        )
        return {
            "take_id": row["take_id"], "content_sha256": row["content_sha256"],
            "status": status, "revision": row["revision"],
            "reviewer_user_id": row["reviewer_user_id"],
            "review_note": row["review_note"],
            "take": take,
        }
