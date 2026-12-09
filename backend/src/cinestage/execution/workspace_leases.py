"""Durable fencing-token leases for cloud workspace workers.

This SQLite implementation is a reference adapter for tests and single-host
deployments. Multi-host production deployments should implement the same
transactional contract with a shared database/coordination service.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from contextlib import closing


class WorkspaceLeaseConflict(RuntimeError):
    """A lease is held by another worker or a fencing token is stale."""


@dataclass(frozen=True, slots=True)
class WorkspaceLease:
    tenant_id: str
    project_id: str
    worker_id: str
    fencing_token: int
    expires_at: str


class SQLiteWorkspaceLeaseStore:
    """Atomic per-project leases with monotonically increasing fencing tokens."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS workspace_leases (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    worker_id TEXT NOT NULL,
                    fencing_token INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, project_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS workspace_fence_counters (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    last_token INTEGER NOT NULL,
                    PRIMARY KEY (tenant_id, project_id)
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        if self.database != ":memory:":
            db.execute("PRAGMA journal_mode=WAL")
        return db

    @staticmethod
    def _identity(tenant_id: str, project_id: str, worker_id: str | None = None):
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("tenant_id must be non-empty")
        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("project_id must be non-empty")
        if worker_id is not None and (not isinstance(worker_id, str) or not worker_id.strip()):
            raise ValueError("worker_id must be non-empty")

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _lease(row) -> WorkspaceLease:
        return WorkspaceLease(row["tenant_id"], row["project_id"], row["worker_id"],
                              row["fencing_token"], row["expires_at"])

    def acquire(self, tenant_id: str, project_id: str, worker_id: str,
                *, lease_seconds: int = 120) -> WorkspaceLease:
        self._identity(tenant_id, project_id, worker_id)
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or lease_seconds < 1:
            raise ValueError("lease_seconds must be a positive integer")
        now = self._now()
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT * FROM workspace_leases WHERE tenant_id=? AND project_id=?",
                (tenant_id, project_id),
            ).fetchone()
            if current is not None and datetime.fromisoformat(current["expires_at"]) > now:
                db.rollback()
                raise WorkspaceLeaseConflict("workspace is already leased")
            counter = db.execute(
                "SELECT last_token FROM workspace_fence_counters WHERE tenant_id=? AND project_id=?",
                (tenant_id, project_id),
            ).fetchone()
            token = (counter["last_token"] if counter else 0) + 1
            db.execute(
                """INSERT INTO workspace_fence_counters(tenant_id,project_id,last_token)
                   VALUES(?,?,?) ON CONFLICT(tenant_id,project_id)
                   DO UPDATE SET last_token=excluded.last_token""",
                (tenant_id, project_id, token),
            )
            db.execute(
                """INSERT INTO workspace_leases(tenant_id,project_id,worker_id,fencing_token,expires_at)
                   VALUES(?,?,?,?,?) ON CONFLICT(tenant_id,project_id) DO UPDATE SET
                   worker_id=excluded.worker_id,fencing_token=excluded.fencing_token,
                   expires_at=excluded.expires_at""",
                (tenant_id, project_id, worker_id, token, expires),
            )
            db.commit()
        return WorkspaceLease(tenant_id, project_id, worker_id, token, expires)

    def renew(self, lease: WorkspaceLease, *, lease_seconds: int = 120) -> WorkspaceLease:
        if not isinstance(lease, WorkspaceLease):
            raise TypeError("lease must be a WorkspaceLease")
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or lease_seconds < 1:
            raise ValueError("lease_seconds must be a positive integer")
        now = self._now()
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                """UPDATE workspace_leases SET expires_at=?
                   WHERE tenant_id=? AND project_id=? AND worker_id=?
                   AND fencing_token=? AND expires_at>?""",
                (expires, lease.tenant_id, lease.project_id, lease.worker_id,
                 lease.fencing_token, now.isoformat()),
            )
            if cur.rowcount != 1:
                db.rollback()
                raise WorkspaceLeaseConflict("lease expired or fencing token is stale")
            db.commit()
        return WorkspaceLease(lease.tenant_id, lease.project_id, lease.worker_id,
                               lease.fencing_token, expires)

    def assert_current(self, lease: WorkspaceLease) -> None:
        if not isinstance(lease, WorkspaceLease):
            raise TypeError("lease must be a WorkspaceLease")
        now = self._now().isoformat()
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT 1 FROM workspace_leases WHERE tenant_id=? AND project_id=?
                   AND worker_id=? AND fencing_token=? AND expires_at>?""",
                (lease.tenant_id, lease.project_id, lease.worker_id,
                 lease.fencing_token, now),
            ).fetchone()
        if row is None:
            raise WorkspaceLeaseConflict("lease is no longer current")

    def release(self, lease: WorkspaceLease) -> None:
        if not isinstance(lease, WorkspaceLease):
            raise TypeError("lease must be a WorkspaceLease")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                """DELETE FROM workspace_leases WHERE tenant_id=? AND project_id=?
                   AND worker_id=? AND fencing_token=?""",
                (lease.tenant_id, lease.project_id, lease.worker_id, lease.fencing_token),
            )
            if cur.rowcount != 1:
                db.rollback()
                raise WorkspaceLeaseConflict("cannot release a lease owned by another worker or token")
            db.commit()
