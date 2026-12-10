"""Durable SQLite queue for CPU scene-review tasks, isolated from generation jobs."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

from .scene_worker import SceneReviewTask


class SceneReviewTaskConflict(RuntimeError):
    pass


class SceneReviewTaskNotFound(LookupError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime) -> str:
    return value.isoformat()


class SQLiteSceneReviewTaskRepository:
    """Small single-node durable queue; use a transactional shared DB adapter in SaaS."""

    def __init__(self, database: str | Path, *, max_attempts: int = 3, retry_delay_seconds: int = 15):
        if max_attempts < 1 or retry_delay_seconds < 0:
            raise ValueError("max_attempts must be positive and retry delay non-negative")
        self.database = str(database)
        if self.database == ":memory:":
            raise ValueError("use a file-backed SQLite database for a durable multi-connection queue")
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        if self.database != ":memory:":
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
        return db

    def _initialize(self):
        with closing(self._connect()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS scene_review_tasks (
              task_id TEXT PRIMARY KEY,
              tenant_id TEXT NOT NULL,
              project_id TEXT NOT NULL,
              task_json TEXT NOT NULL,
              input_sha256 TEXT NOT NULL,
              status TEXT NOT NULL,
              attempts INTEGER NOT NULL DEFAULT 0,
              max_attempts INTEGER NOT NULL,
              available_at TEXT NOT NULL,
              lease_owner TEXT,
              lease_expires_at TEXT,
              result_json TEXT,
              error TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_scene_review_claim
              ON scene_review_tasks(status, available_at, lease_expires_at, created_at);
            CREATE INDEX IF NOT EXISTS idx_scene_review_scope
              ON scene_review_tasks(tenant_id, project_id, created_at);
            """)

    @staticmethod
    def _task_payload(task: SceneReviewTask) -> dict[str, Any]:
        return {
            "task_id": task.task_id, "tenant_id": task.tenant_id,
            "project_id": task.project_id, "video_path": task.video_path,
            "shot_ids": list(task.shot_ids), "asset_snapshot_id": task.asset_snapshot_id,
            "asset_snapshot_sha256": task.asset_snapshot_sha256,
        }

    def enqueue(self, task: SceneReviewTask) -> tuple[bool, str]:
        payload = self._task_payload(task)
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        import hashlib
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        now = _stamp(_now())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT input_sha256 FROM scene_review_tasks WHERE task_id=?",
                                  (task.task_id,)).fetchone()
            if existing:
                if existing["input_sha256"] != digest:
                    db.rollback()
                    raise SceneReviewTaskConflict("task_id already exists with different immutable input")
                db.commit()
                return False, task.task_id
            db.execute("""INSERT INTO scene_review_tasks
                (task_id,tenant_id,project_id,task_json,input_sha256,status,attempts,max_attempts,
                 available_at,created_at,updated_at)
                VALUES(?,?,?,?,?,'queued',0,?,?,?,?)""",
                (task.task_id, task.tenant_id, task.project_id, canonical, digest,
                 self.max_attempts, now, now, now))
            db.commit()
        return True, task.task_id

    def claim_next(self, worker_id: str, *, lease_seconds: int) -> SceneReviewTask | None:
        if not worker_id.strip() or lease_seconds < 1:
            raise ValueError("worker_id and positive lease_seconds are required")
        now_dt = _now()
        now, expiry = _stamp(now_dt), _stamp(now_dt + timedelta(seconds=lease_seconds))
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            # A worker that disappeared after its final attempt must not leave a
            # permanently-running task that can never be claimed again.
            db.execute("""UPDATE scene_review_tasks SET status='failed', lease_owner=NULL,
                lease_expires_at=NULL, error=COALESCE(error,'worker lease expired after final attempt'),
                updated_at=? WHERE status='running' AND lease_expires_at<=? AND attempts>=max_attempts""",
                (now, now))
            row = db.execute("""SELECT * FROM scene_review_tasks WHERE
                (status='queued' AND available_at<=?) OR
                (status='running' AND lease_expires_at<=? AND attempts<max_attempts)
                ORDER BY created_at LIMIT 1""", (now, now)).fetchone()
            if row is None:
                db.commit()
                return None
            db.execute("""UPDATE scene_review_tasks SET status='running', attempts=attempts+1,
                lease_owner=?, lease_expires_at=?, error=NULL, updated_at=? WHERE task_id=?""",
                (worker_id, expiry, now, row["task_id"]))
            db.commit()
            data = json.loads(row["task_json"])
            return SceneReviewTask(
                task_id=data["task_id"], tenant_id=data["tenant_id"], project_id=data["project_id"],
                video_path=data["video_path"], shot_ids=tuple(data["shot_ids"]),
                asset_snapshot_id=data["asset_snapshot_id"],
                asset_snapshot_sha256=data["asset_snapshot_sha256"],
            )

    def renew_lease(self, task_id: str, worker_id: str, *, lease_seconds: int) -> None:
        if lease_seconds < 1:
            raise ValueError("lease_seconds must be positive")
        now_dt = _now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""UPDATE scene_review_tasks SET lease_expires_at=?, updated_at=?
                WHERE task_id=? AND status='running' AND lease_owner=? AND lease_expires_at>?""",
                (_stamp(now_dt + timedelta(seconds=lease_seconds)), _stamp(now_dt),
                 task_id, worker_id, _stamp(now_dt)))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                db.rollback()
                raise SceneReviewTaskConflict("task lease is missing, expired, or owned by another worker")
            db.commit()

    def heartbeat(self, task_id: str, worker_id: str, lease_seconds: int) -> None:
        """LeaseHeartbeat-compatible renewal method."""
        self.renew_lease(task_id, worker_id, lease_seconds=lease_seconds)

    def complete(self, task_id: str, worker_id: str, *, result: dict[str, Any]) -> None:
        now = _stamp(_now())
        canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""UPDATE scene_review_tasks SET status='succeeded', result_json=?,
                lease_owner=NULL, lease_expires_at=NULL, error=NULL, updated_at=?
                WHERE task_id=? AND status='running' AND lease_owner=? AND lease_expires_at>?""",
                (canonical, now, task_id, worker_id, now))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                db.rollback()
                raise SceneReviewTaskConflict("cannot complete a task without its active lease")
            db.commit()

    def fail(self, task_id: str, worker_id: str, *, error: str) -> None:
        now_dt = _now()
        now = _stamp(now_dt)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT attempts,max_attempts FROM scene_review_tasks
                WHERE task_id=? AND status='running' AND lease_owner=? AND lease_expires_at>?""",
                (task_id, worker_id, now)).fetchone()
            if row is None:
                db.rollback()
                raise SceneReviewTaskConflict("cannot fail a task without its active lease")
            terminal = row["attempts"] >= row["max_attempts"]
            available = _stamp(now_dt + timedelta(seconds=self.retry_delay_seconds))
            db.execute("""UPDATE scene_review_tasks SET status=?, available_at=?, error=?,
                lease_owner=NULL, lease_expires_at=NULL, updated_at=? WHERE task_id=?""",
                ("failed" if terminal else "queued", available, error[:1000], now, task_id))
            db.commit()

    def get(self, task_id: str, *, tenant_id: str, project_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute("""SELECT task_id,status,attempts,max_attempts,result_json,error,
                created_at,updated_at FROM scene_review_tasks
                WHERE task_id=? AND tenant_id=? AND project_id=?""",
                (task_id, tenant_id, project_id)).fetchone()
            if row is None:
                raise SceneReviewTaskNotFound(task_id)
            return {**dict(row), "result": json.loads(row["result_json"]) if row["result_json"] else None}
