"""Durable SQLite store for idempotent speech-generation jobs.

SQLite is suitable for a single desktop runtime or a single-host worker.
Cloud deployments should provide the same atomic contract with a shared
transactional database; this module does not pretend local SQLite is distributed.
"""
from __future__ import annotations

import hashlib
import json
from contextlib import closing
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cinestage.editorial.dialogue import SpeechTake


class SpeechIdempotencyConflict(ValueError):
    """An idempotency key was reused for a different immutable request."""


class SpeechJobStateError(RuntimeError):
    """A speech job transition did not satisfy its lease/state preconditions."""


class SQLiteSpeechGenerationStore:
    """Transactional job/take persistence with lease-based crash recovery."""

    def __init__(self, database_path: str | Path, *, lease_seconds: int = 180):
        if lease_seconds < 10:
            raise ValueError("lease_seconds must be at least 10")
        self.database_path = str(database_path)
        self.lease_seconds = lease_seconds
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS speech_generation_jobs (
                    job_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    request_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','running','succeeded','failed')),
                    lease_token TEXT,
                    lease_expires_at TEXT,
                    take_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(tenant_id, project_id, idempotency_key)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS speech_generation_status_lease
                ON speech_generation_jobs(status, lease_expires_at)
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database_path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    @staticmethod
    def request_digest(request: dict[str, Any]) -> str:
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def create_or_get(self, *, tenant_id: str, project_id: str, idempotency_key: str,
                      request_sha256: str) -> dict[str, Any]:
        if not tenant_id.strip() or not project_id.strip() or not idempotency_key.strip():
            raise ValueError("tenant_id, project_id, and idempotency_key must not be blank")
        if len(request_sha256) != 64 or any(c not in "0123456789abcdef" for c in request_sha256):
            raise ValueError("request_sha256 must be a lowercase SHA-256 digest")
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM speech_generation_jobs WHERE tenant_id=? AND project_id=? AND idempotency_key=?",
                (tenant_id, project_id, idempotency_key),
            ).fetchone()
            if row:
                if row["request_sha256"] != request_sha256:
                    db.rollback()
                    raise SpeechIdempotencyConflict("idempotency key is already bound to a different speech request")
                db.commit()
                return dict(row)
            job_id = str(uuid.uuid4())
            db.execute(
                """INSERT INTO speech_generation_jobs
                (job_id,tenant_id,project_id,idempotency_key,request_sha256,status,created_at,updated_at)
                VALUES(?,?,?,?,?,'pending',?,?)""",
                (job_id, tenant_id, project_id, idempotency_key, request_sha256, now, now),
            )
            row = db.execute("SELECT * FROM speech_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
            db.commit()
            return dict(row)

    def claim(self, job_id: str) -> dict[str, Any] | None:
        now = datetime.now(timezone.utc)
        token = str(uuid.uuid4())
        expires = (now + timedelta(seconds=self.lease_seconds)).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM speech_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None or row["status"] in {"succeeded", "failed"}:
                db.commit()
                return None
            lease_expired = not row["lease_expires_at"] or row["lease_expires_at"] <= now.isoformat()
            if row["status"] == "running" and not lease_expired:
                db.commit()
                return None
            db.execute(
                """UPDATE speech_generation_jobs SET status='running', lease_token=?,
                lease_expires_at=?, updated_at=? WHERE job_id=?""",
                (token, expires, now.isoformat(), job_id),
            )
            claimed = db.execute("SELECT * FROM speech_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
            db.commit()
            return dict(claimed)

    def renew_lease(self, *, job_id: str, lease_token: str) -> bool:
        """Extend a running job lease only while the caller still owns its token."""
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(seconds=self.lease_seconds)).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """UPDATE speech_generation_jobs SET lease_expires_at=?, updated_at=?
                WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>?""",
                (expires, now.isoformat(), job_id, lease_token, now.isoformat()),
            )
            if cursor.rowcount != 1:
                db.rollback()
                return False
            db.commit()
            return True

    def complete(self, *, job_id: str, lease_token: str, take: SpeechTake) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        payload = take.model_dump_json()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """UPDATE speech_generation_jobs SET status='succeeded', take_json=?,
                lease_token=NULL, lease_expires_at=NULL, error=NULL, updated_at=?
                WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>?""",
                (payload, now, job_id, lease_token, now),
            )
            if cursor.rowcount != 1:
                db.rollback()
                raise SpeechJobStateError("speech job lease was lost before completion")
            row = db.execute("SELECT * FROM speech_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
            db.commit()
            return dict(row)

    def fail(self, *, job_id: str, lease_token: str, error: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """UPDATE speech_generation_jobs SET status='failed', error=?,
                lease_token=NULL, lease_expires_at=NULL, updated_at=?
                WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>?""",
                (error[:4000], now, job_id, lease_token, now),
            )
            if cursor.rowcount != 1:
                db.rollback()
                raise SpeechJobStateError("speech job lease was lost before failure was recorded")
            row = db.execute("SELECT * FROM speech_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
            db.commit()
            return dict(row)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM speech_generation_jobs WHERE job_id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    @staticmethod
    def take_from_job(job: dict[str, Any]) -> SpeechTake | None:
        if job.get("status") != "succeeded" or not job.get("take_json"):
            return None
        return SpeechTake.model_validate_json(job["take_json"])
