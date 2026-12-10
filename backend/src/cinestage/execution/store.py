"""Durable SQLite execution queue with generation attempts separated from polling."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
import secrets
import math
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .models import ExecutionJob, JobAttempt, JobStatus


class JobConflictError(RuntimeError):
    pass


class JobNotFoundError(LookupError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class JobStore:
    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        conn = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        if self.database != ":memory:":
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _initialize(self):
        with closing(self._connect()) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
              job_id TEXT PRIMARY KEY, tenant_id TEXT, project_id TEXT, idempotency_key TEXT NOT NULL UNIQUE,
              route TEXT NOT NULL, provider_id TEXT NOT NULL, model_id TEXT NOT NULL,
              status TEXT NOT NULL, input_sha256 TEXT NOT NULL, input_snapshot TEXT NOT NULL,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
              max_attempts INTEGER NOT NULL, next_attempt_at TEXT, next_poll_at TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
              lease_owner TEXT, lease_expires_at TEXT, provider_job_id TEXT,
              output TEXT, error TEXT, estimated_cost REAL, actual_cost REAL
            );
            CREATE TABLE IF NOT EXISTS authorization_receipts (
              receipt_hash TEXT PRIMARY KEY, tenant_id TEXT, project_id TEXT, user_id TEXT NOT NULL,
              revision_id TEXT NOT NULL, revision_sha256 TEXT NOT NULL,
              plan_sha256 TEXT NOT NULL, route TEXT NOT NULL,
              provider_id TEXT NOT NULL, model_id TEXT NOT NULL,
              estimated_cost REAL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL,
              consumed_at TEXT, consumed_job_id TEXT
            );
            CREATE TABLE IF NOT EXISTS job_attempts (
              job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
              attempt_number INTEGER NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
              provider_job_id TEXT, status TEXT NOT NULL, error TEXT, output TEXT,
              estimated_cost REAL, actual_cost REAL,
              PRIMARY KEY(job_id, attempt_number)
            );
            CREATE TABLE IF NOT EXISTS job_events (
              event_id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL REFERENCES jobs(job_id),
              occurred_at TEXT NOT NULL, event_type TEXT NOT NULL, details TEXT NOT NULL
            );
            """)
            columns = {r["name"] for r in db.execute("PRAGMA table_info(jobs)")}
            if "tenant_id" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN tenant_id TEXT")
            if "project_id" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN project_id TEXT")
            if "next_poll_at" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN next_poll_at TEXT")
            if "cancel_requested" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0")
            receipt_columns = {r["name"] for r in db.execute("PRAGMA table_info(authorization_receipts)")}
            if "tenant_id" not in receipt_columns:
                db.execute("ALTER TABLE authorization_receipts ADD COLUMN tenant_id TEXT")
            if "project_id" not in receipt_columns:
                db.execute("ALTER TABLE authorization_receipts ADD COLUMN project_id TEXT")
            # SQLite cannot drop an inline UNIQUE constraint; rebuild the parent table.
            unique_idempotency = False
            for index in db.execute("PRAGMA index_list(jobs)").fetchall():
                if index["unique"]:
                    cols = [row["name"] for row in db.execute("PRAGMA index_info(" + str(index["name"]) + ")").fetchall()]
                    if cols == ["idempotency_key"]:
                        unique_idempotency = True
                        break
            if unique_idempotency:
                # Keep the parent-table rebuild and replacement uniqueness rule atomic.
                db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE jobs_new (
                  job_id TEXT PRIMARY KEY, tenant_id TEXT, project_id TEXT, idempotency_key TEXT NOT NULL,
                  route TEXT NOT NULL, provider_id TEXT NOT NULL, model_id TEXT NOT NULL, status TEXT NOT NULL,
                  input_sha256 TEXT NOT NULL, input_snapshot TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                  attempt_count INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL, next_attempt_at TEXT, next_poll_at TEXT,
                  cancel_requested INTEGER NOT NULL DEFAULT 0, lease_owner TEXT, lease_expires_at TEXT, provider_job_id TEXT,
                  output TEXT, error TEXT, estimated_cost REAL, actual_cost REAL,
                  UNIQUE(tenant_id, project_id, idempotency_key)
                );
                INSERT INTO jobs_new SELECT job_id,tenant_id,project_id,idempotency_key,route,provider_id,model_id,status,
                  input_sha256,input_snapshot,created_at,updated_at,attempt_count,max_attempts,next_attempt_at,next_poll_at,
                  cancel_requested,lease_owner,lease_expires_at,provider_job_id,output,error,estimated_cost,actual_cost FROM jobs;
                DROP TABLE jobs;
                ALTER TABLE jobs_new RENAME TO jobs;
                CREATE UNIQUE INDEX idx_jobs_legacy_idempotency ON jobs(idempotency_key)
                  WHERE tenant_id IS NULL OR project_id IS NULL;
                COMMIT;
                """)
            else:
                db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_legacy_idempotency ON jobs(idempotency_key) WHERE tenant_id IS NULL OR project_id IS NULL")
            db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_tenant_project ON jobs(tenant_id, project_id, created_at)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_claim ON jobs(status, next_attempt_at, next_poll_at, created_at)")
            db.execute("PRAGMA foreign_keys=ON")
            if db.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("jobs table migration left foreign-key violations")

    def create_job(self, *, idempotency_key: str, route: str, provider_id: str, model_id: str,
                   input_snapshot: dict[str, Any], max_attempts: int = 3,
                   estimated_cost: float | None = None) -> tuple[ExecutionJob, bool]:
        if not idempotency_key.strip():
            raise ValueError("idempotency_key must not be blank")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if estimated_cost is not None and (not math.isfinite(estimated_cost) or estimated_cost < 0):
            raise ValueError("estimated_cost must be finite and non-negative")
        canonical = _json(input_snapshot)
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM jobs WHERE tenant_id IS NULL AND project_id IS NULL AND idempotency_key=?", (idempotency_key,)).fetchone()
            if existing:
                if (existing["input_sha256"] != digest or existing["route"] != route
                        or existing["provider_id"] != provider_id or existing["model_id"] != model_id):
                    db.rollback()
                    raise JobConflictError("idempotency key already exists with different execution input")
                db.commit()
                return self._load(existing["job_id"], db), False
            job_id = str(uuid.uuid4())
            db.execute("""INSERT INTO jobs(job_id,idempotency_key,route,provider_id,model_id,status,
                input_sha256,input_snapshot,created_at,updated_at,max_attempts,estimated_cost)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id, idempotency_key, route, provider_id, model_id, JobStatus.QUEUED.value,
                 digest, canonical, _iso(now), _iso(now), max_attempts, estimated_cost))
            self._event(db, job_id, "queued", {"input_sha256": digest})
            db.commit()
            return self._load(job_id), True


    def issue_authorization_receipt(self, *, user_id: str, revision_id: str,
            revision_sha256: str, plan_sha256: str, route: str,
            provider_id: str, model_id: str, estimated_cost: float | None,
            expires_at: datetime, tenant_id: str | None = None, project_id: str | None = None) -> str:
        if not user_id.strip() or not revision_id.strip() or not route.strip():
            raise ValueError("user, revision and route are required")
        if (tenant_id is None) != (project_id is None) or (
                tenant_id is not None and (not tenant_id.strip() or not project_id.strip())):
            raise ValueError("tenant_id and project_id must both be non-blank or both be absent")
        if estimated_cost is not None and (not math.isfinite(estimated_cost) or estimated_cost < 0):
            raise ValueError("estimated_cost must be finite and non-negative")
        now = _now()
        if expires_at.tzinfo is None or expires_at <= now:
            raise ValueError("receipt expiry must be a future timezone-aware datetime")
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            db.execute("INSERT INTO authorization_receipts(receipt_hash,user_id,revision_id,revision_sha256,plan_sha256,route,provider_id,model_id,estimated_cost,expires_at,created_at,tenant_id,project_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (token_hash,user_id,revision_id,revision_sha256,plan_sha256,route,provider_id,model_id,estimated_cost,_iso(expires_at),_iso(now),tenant_id,project_id))
        return token

    def create_job_with_receipt(self, *, receipt: str, user_id: str,
            revision_id: str, revision_sha256: str, plan_sha256: str,
            idempotency_key: str, route: str, provider_id: str, model_id: str,
            input_snapshot: dict[str, Any], max_attempts: int = 3,
            estimated_cost: float | None = None, tenant_id: str | None = None,
            project_id: str | None = None) -> tuple[ExecutionJob, bool]:
        if not idempotency_key.strip() or max_attempts < 1:
            raise ValueError("valid idempotency_key and max_attempts are required")
        if estimated_cost is not None and (not math.isfinite(estimated_cost) or estimated_cost < 0):
            raise ValueError("estimated_cost must be finite and non-negative")
        if (tenant_id is None) != (project_id is None) or (
                tenant_id is not None and (not tenant_id.strip() or not project_id.strip())):
            raise ValueError("tenant_id and project_id must both be non-blank or both be absent")
        canonical = _json(input_snapshot)
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        receipt_hash = hashlib.sha256(receipt.encode("utf-8")).hexdigest()
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            auth = db.execute("SELECT * FROM authorization_receipts WHERE receipt_hash=?", (receipt_hash,)).fetchone()
            if auth is None:
                db.rollback()
                raise JobConflictError("authorization receipt is invalid")
            if (auth["user_id"] != user_id or auth["revision_id"] != revision_id or auth["revision_sha256"] != revision_sha256
                    or auth["tenant_id"] != tenant_id or auth["project_id"] != project_id):
                db.rollback()
                raise JobConflictError("authorization receipt identity or revision binding mismatch")
            if auth["plan_sha256"] != plan_sha256 or auth["route"] != route or auth["provider_id"] != provider_id or auth["model_id"] != model_id:
                db.rollback()
                raise JobConflictError("authorization receipt does not match the execution plan")
            if auth["estimated_cost"] != estimated_cost:
                db.rollback()
                raise JobConflictError("authorization receipt cost estimate mismatch")
            existing = db.execute("SELECT * FROM jobs WHERE tenant_id IS ? AND project_id IS ? AND idempotency_key=?", (tenant_id, project_id, idempotency_key)).fetchone()
            if auth["consumed_at"] is not None:
                if (existing is not None and auth["consumed_job_id"] == existing["job_id"]
                    and existing["input_sha256"] == digest and existing["route"] == route
                    and existing["provider_id"] == provider_id and existing["model_id"] == model_id
                    and existing["tenant_id"] == tenant_id and existing["project_id"] == project_id):
                    db.commit()
                    return self._load(existing["job_id"], db), False
                db.rollback()
                raise JobConflictError("authorization receipt has already been consumed")
            if auth["expires_at"] <= _iso(now):
                db.rollback()
                raise JobConflictError("authorization receipt has expired")
            if existing is not None:
                db.rollback()
                raise JobConflictError("idempotency key already exists without this receipt's job")
            job_id = str(uuid.uuid4())
            db.execute("""INSERT INTO jobs(job_id,idempotency_key,route,provider_id,model_id,status,
                input_sha256,input_snapshot,created_at,updated_at,max_attempts,estimated_cost,tenant_id,project_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id,idempotency_key,route,provider_id,model_id,JobStatus.QUEUED.value,
                 digest,canonical,_iso(now),_iso(now),max_attempts,estimated_cost,tenant_id,project_id))
            self._event(db,job_id,"queued",{"input_sha256":digest,"authorization_revision_id":revision_id})
            db.execute("UPDATE authorization_receipts SET consumed_at=?,consumed_job_id=? WHERE receipt_hash=? AND consumed_at IS NULL",
                       (_iso(now),job_id,receipt_hash))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                db.rollback()
                raise JobConflictError("authorization receipt could not be consumed")
            db.commit()
            return self._load(job_id), True

    def _event(self, db, job_id, kind, details):
        db.execute("INSERT INTO job_events(job_id,occurred_at,event_type,details) VALUES(?,?,?,?)",
                   (job_id, _iso(_now()), kind, _json(details)))

    def _load(self, job_id: str, db=None) -> ExecutionJob:
        own = db is None
        conn = self._connect() if own else db
        try:
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            attempts = conn.execute("SELECT * FROM job_attempts WHERE job_id=? ORDER BY attempt_number",
                                    (job_id,)).fetchall()
            return ExecutionJob(
                job_id=row["job_id"], tenant_id=row["tenant_id"], project_id=row["project_id"],
                idempotency_key=row["idempotency_key"], route=row["route"],
                provider_id=row["provider_id"], model_id=row["model_id"], status=row["status"],
                input_sha256=row["input_sha256"], input_snapshot=json.loads(row["input_snapshot"]),
                created_at=row["created_at"], updated_at=row["updated_at"], attempt_count=row["attempt_count"],
                max_attempts=row["max_attempts"], next_attempt_at=row["next_attempt_at"],
                next_poll_at=row["next_poll_at"], cancel_requested=bool(row["cancel_requested"]), lease_owner=row["lease_owner"],
                lease_expires_at=row["lease_expires_at"], provider_job_id=row["provider_job_id"],
                output=json.loads(row["output"]) if row["output"] else None, error=row["error"],
                estimated_cost=row["estimated_cost"], actual_cost=row["actual_cost"],
                attempts=tuple(JobAttempt(
                    attempt_number=a["attempt_number"], started_at=a["started_at"],
                    finished_at=a["finished_at"], provider_job_id=a["provider_job_id"],
                    status=a["status"], error=a["error"],
                    output=json.loads(a["output"]) if a["output"] else None,
                    estimated_cost=a["estimated_cost"], actual_cost=a["actual_cost"])
                    for a in attempts))
        finally:
            if own:
                conn.close()

    def get_job(self, job_id: str) -> ExecutionJob:
        return self._load(job_id)

    def get_job_scoped(self, job_id: str, *, tenant_id: str, project_id: str) -> ExecutionJob:
        with closing(self._connect()) as db:
            row = db.execute("SELECT job_id FROM jobs WHERE job_id=? AND tenant_id=? AND project_id=?",
                             (job_id, tenant_id, project_id)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            return self._load(job_id, db)

    def list_jobs_scoped(self, *, tenant_id: str, project_id: str, limit: int = 100) -> tuple[ExecutionJob, ...]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with closing(self._connect()) as db:
            ids = [r["job_id"] for r in db.execute(
                "SELECT job_id FROM jobs WHERE tenant_id=? AND project_id=? ORDER BY created_at DESC LIMIT ?",
                (tenant_id, project_id, limit))]
            return tuple(self._load(i, db) for i in ids)

    def list_jobs(self, limit: int = 100) -> tuple[ExecutionJob, ...]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with closing(self._connect()) as db:
            ids = [r["job_id"] for r in db.execute(
                "SELECT job_id FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,))]
            return tuple(self._load(i, db) for i in ids)

    def request_cancel_scoped(self, job_id: str, *, tenant_id: str, project_id: str) -> ExecutionJob:
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT status FROM jobs
                WHERE job_id=? AND tenant_id=? AND project_id=?""",
                (job_id, tenant_id, project_id)).fetchone()
            if row is None:
                db.rollback()
                raise JobNotFoundError(job_id)
            if row["status"] in ("succeeded", "failed", "cancelled"):
                db.rollback()
                raise JobConflictError("terminal jobs cannot be cancelled")
            db.execute("""UPDATE jobs SET cancel_requested=1,updated_at=?
                WHERE job_id=? AND tenant_id=? AND project_id=?""",
                (_iso(now), job_id, tenant_id, project_id))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                db.rollback()
                raise JobNotFoundError(job_id)
            self._event(db, job_id, "cancel_requested", {})
            db.commit()
            return self._load(job_id, db)

    def list_job_events_scoped(self, job_id: str, *, tenant_id: str, project_id: str) -> tuple[dict[str, Any], ...]:
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT e.event_id, e.occurred_at, e.event_type, e.details
                FROM job_events e JOIN jobs j ON j.job_id=e.job_id
                WHERE e.job_id=? AND j.tenant_id=? AND j.project_id=?
                ORDER BY e.event_id""", (job_id, tenant_id, project_id)).fetchall()
            if not rows:
                exists = db.execute("SELECT 1 FROM jobs WHERE job_id=? AND tenant_id=? AND project_id=?",
                                    (job_id, tenant_id, project_id)).fetchone()
                if exists is None:
                    raise JobNotFoundError(job_id)
            return tuple({"event_id": row["event_id"], "occurred_at": row["occurred_at"],
                          "event_type": row["event_type"], "details": json.loads(row["details"])}
                         for row in rows)

    def claim_next(self, worker_id: str, lease_seconds: int = 120) -> ExecutionJob | None:
        if not worker_id.strip() or lease_seconds < 1:
            raise ValueError("worker_id and positive lease_seconds are required")
        now = _now()
        expiry = now + timedelta(seconds=lease_seconds)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT * FROM jobs WHERE
                (status='queued' AND (next_attempt_at IS NULL OR next_attempt_at<=?))
                OR (status='running' AND (
                    (lease_owner IS NULL AND (next_poll_at IS NULL OR next_poll_at<=?))
                    OR (lease_expires_at IS NOT NULL AND lease_expires_at<=?)
                )) ORDER BY created_at LIMIT 1""", (_iso(now), _iso(now), _iso(now))).fetchone()
            if not row:
                db.commit()
                return None

            # A persisted provider_job_id means this is a poll/recovery cycle, not a new generation.
            is_poll = row["status"] == "running" and bool(row["provider_job_id"])
            if is_poll:
                attempt = row["attempt_count"]
                previous_owner = row["lease_owner"]
                if previous_owner and row["lease_expires_at"] and row["lease_expires_at"] <= _iso(now):
                    self._event(db, row["job_id"], "poll_lease_expired",
                                {"previous_worker": previous_owner, "attempt": attempt})
            else:
                attempt = row["attempt_count"] + 1
                # If a worker died before persisting the provider submission, close its attempt,
                # including the final attempt that exhausts the retry budget.
                if row["status"] == "running" and row["attempt_count"]:
                    db.execute("""UPDATE job_attempts SET status='interrupted',finished_at=?,
                        error='worker lease expired before provider job id was persisted'
                        WHERE job_id=? AND attempt_number=? AND finished_at IS NULL""",
                        (_iso(now), row["job_id"], row["attempt_count"]))
                if attempt > row["max_attempts"]:
                    db.execute("UPDATE jobs SET status='failed',error='maximum attempts exhausted',updated_at=?,lease_owner=NULL,lease_expires_at=NULL WHERE job_id=?",
                               (_iso(now), row["job_id"]))
                    self._event(db, row["job_id"], "failed", {"reason": "maximum attempts exhausted"})
                    db.commit()
                    return None
            db.execute("""UPDATE jobs SET status='running',attempt_count=?,lease_owner=?,lease_expires_at=?,
                updated_at=?,next_attempt_at=NULL,next_poll_at=NULL,error=NULL WHERE job_id=?""",
                (attempt, worker_id, _iso(expiry), _iso(now), row["job_id"]))
            if not is_poll:
                db.execute("INSERT INTO job_attempts(job_id,attempt_number,started_at,status) VALUES(?,?,?,'running')",
                           (row["job_id"], attempt, _iso(now)))
            self._event(db, row["job_id"], "poll_claimed" if is_poll else "claimed",
                        {"worker_id": worker_id, "attempt": attempt})
            db.commit()
            return self._load(row["job_id"])


    def heartbeat(self, job_id: str, worker_id: str, lease_seconds: int = 120) -> ExecutionJob:
        if lease_seconds < 1:
            raise ValueError("lease_seconds must be positive")
        now = _now()
        expiry = now + timedelta(seconds=lease_seconds)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status,lease_owner,cancel_requested FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            if row["status"] != "running" or row["lease_owner"] != worker_id:
                db.rollback()
                raise JobConflictError("only the current lease owner can heartbeat")
            if row["cancel_requested"]:
                db.rollback()
                raise JobConflictError("job cancellation has been requested")
            db.execute("UPDATE jobs SET lease_expires_at=?,updated_at=? WHERE job_id=?", (_iso(expiry), _iso(now), job_id))
            self._event(db, job_id, "lease_heartbeat", {"worker_id": worker_id, "lease_expires_at": _iso(expiry)})
            db.commit()
            return self._load(job_id)

    def request_cancel(self, job_id: str) -> ExecutionJob:
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            if row["status"] in ("succeeded", "failed", "cancelled"):
                db.rollback()
                raise JobConflictError("terminal jobs cannot be cancelled")
            db.execute("UPDATE jobs SET cancel_requested=1,updated_at=? WHERE job_id=?", (_iso(now), job_id))
            self._event(db, job_id, "cancel_requested", {})
            db.commit()
            return self._load(job_id)

    def finalize_cancel(self, job_id: str, *, error: str | None = None) -> ExecutionJob:
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status,cancel_requested,attempt_count FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            if not row["cancel_requested"]:
                db.rollback()
                raise JobConflictError("cancellation was not requested")
            if row["status"] in ("succeeded", "failed"):
                db.rollback()
                raise JobConflictError("job reached a terminal state before cancellation completed")
            if row["status"] == "running" and row["attempt_count"]:
                db.execute("""UPDATE job_attempts SET status='cancelled',finished_at=?,error=COALESCE(?,error)
                    WHERE job_id=? AND attempt_number=? AND finished_at IS NULL""",
                    (_iso(now), error, job_id, row["attempt_count"]))
            db.execute("""UPDATE jobs SET status='cancelled',updated_at=?,lease_owner=NULL,
                lease_expires_at=NULL,next_poll_at=NULL,next_attempt_at=NULL,error=? WHERE job_id=?""",
                (_iso(now), error, job_id))
            self._event(db, job_id, "cancelled", {"provider_cancel_error": error})
            db.commit()
            return self._load(job_id)

    def record_submission(self, job_id: str, worker_id: str, provider_job_id: str,
                          estimated_cost: float | None = None) -> ExecutionJob:
        if not provider_job_id.strip():
            raise ValueError("provider_job_id must not be blank")
        if estimated_cost is not None and estimated_cost < 0:
            raise ValueError("estimated_cost cannot be negative")
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            if row["status"] != "running" or row["lease_owner"] != worker_id:
                db.rollback()
                raise JobConflictError("only the current lease owner can persist a provider submission")
            if row["provider_job_id"] and row["provider_job_id"] != provider_job_id:
                db.rollback()
                raise JobConflictError("provider job id cannot be replaced")
            db.execute("UPDATE jobs SET provider_job_id=?,estimated_cost=COALESCE(?,estimated_cost) WHERE job_id=?",
                       (provider_job_id, estimated_cost, job_id))
            db.execute("""UPDATE job_attempts SET provider_job_id=?,estimated_cost=COALESCE(?,estimated_cost)
                WHERE job_id=? AND attempt_number=?""",
                (provider_job_id, estimated_cost, job_id, row["attempt_count"]))
            self._event(db, job_id, "provider_submitted", {"provider_job_id": provider_job_id})
            db.commit()
            return self._load(job_id)

    def schedule_poll(self, job_id: str, worker_id: str, *, provider_job_id: str,
                      delay_seconds: int = 5, error: str | None = None) -> ExecutionJob:
        now = _now()
        next_poll = now + timedelta(seconds=max(1, delay_seconds))
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            if row["status"] != "running" or row["lease_owner"] != worker_id:
                db.rollback()
                raise JobConflictError("only the current lease owner can schedule polling")
            if row["provider_job_id"] and row["provider_job_id"] != provider_job_id:
                db.rollback()
                raise JobConflictError("provider job id does not match the persisted submission")
            db.execute("""UPDATE jobs SET provider_job_id=?,status='running',next_poll_at=?,
                lease_owner=NULL,lease_expires_at=NULL,updated_at=?,error=? WHERE job_id=?""",
                (provider_job_id, _iso(next_poll), _iso(now), error, job_id))
            db.execute("UPDATE job_attempts SET provider_job_id=?,error=? WHERE job_id=? AND attempt_number=?",
                       (provider_job_id, error, job_id, row["attempt_count"]))
            self._event(db, job_id, "poll_scheduled",
                        {"provider_job_id": provider_job_id, "next_poll_at": _iso(next_poll), "error": error})
            db.commit()
            return self._load(job_id)

    def finish_attempt(self, job_id: str, worker_id: str, *, success: bool,
                       provider_job_id: str | None = None, output: dict | None = None,
                       error: str | None = None, actual_cost: float | None = None,
                       retry_delay_seconds: int = 30) -> ExecutionJob:
        if actual_cost is not None and actual_cost < 0:
            raise ValueError("actual_cost cannot be negative")
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise JobNotFoundError(job_id)
            if row["status"] != "running" or row["lease_owner"] != worker_id:
                db.rollback()
                raise JobConflictError("only the current lease owner can finish a running job")
            if row["cancel_requested"]:
                db.rollback()
                raise JobConflictError("job cancellation has been requested")
            attempt = row["attempt_count"]
            final_status = JobStatus.SUCCEEDED.value if success else (
                JobStatus.QUEUED.value if attempt < row["max_attempts"] else JobStatus.FAILED.value)
            next_at = _iso(now + timedelta(seconds=max(0, retry_delay_seconds))) if final_status == "queued" else None
            output_json = _json(output) if output is not None else None
            attempt_status = "succeeded" if success else "failed"
            db.execute("""UPDATE job_attempts SET finished_at=?,provider_job_id=COALESCE(?,provider_job_id),
                status=?,error=?,output=?,actual_cost=? WHERE job_id=? AND attempt_number=?""",
                (_iso(now), provider_job_id, attempt_status, error, output_json, actual_cost, job_id, attempt))
            db.execute("""UPDATE jobs SET status=?,updated_at=?,next_attempt_at=?,next_poll_at=NULL,
                lease_owner=NULL,lease_expires_at=NULL,provider_job_id=NULL,output=?,error=?,
                actual_cost=COALESCE(?,actual_cost) WHERE job_id=?""",
                (final_status, _iso(now), next_at, output_json, error, actual_cost, job_id))
            self._event(db, job_id, final_status,
                        {"attempt": attempt, "provider_job_id": provider_job_id, "error": error,
                         "actual_cost": actual_cost})
            db.commit()
            return self._load(job_id)

    def cancel(self, job_id: str) -> ExecutionJob:
        now = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                raise JobNotFoundError(job_id)
            if row["status"] not in ("queued", "needs_review"):
                db.rollback()
                raise JobConflictError("only queued or needs_review jobs can be cancelled")
            db.execute("UPDATE jobs SET status='cancelled',updated_at=? WHERE job_id=?", (_iso(now), job_id))
            self._event(db, job_id, "cancelled", {})
            db.commit()
            return self._load(job_id)
