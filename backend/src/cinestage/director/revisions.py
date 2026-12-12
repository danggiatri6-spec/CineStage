"""Append-only SQLite revision storage for Director Intent snapshots."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from .errors import DirectorIntentError
from .validation import validate_director_intent


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _canonical(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(serialized: str) -> str:
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class RevisionChange:
    path: str
    before: Any
    after: Any


@dataclass(frozen=True, slots=True)
class RevisionRecord:
    intent_id: str
    revision_id: str
    parent_revision_id: str | None
    status: str
    content: dict[str, Any]
    content_sha256: str
    created_at: str
    created_by: str
    approved_at: str | None
    approved_by: str | None
    locked_at: str | None
    tenant_id: str | None = None
    project_id: str | None = None


class RevisionStore:
    """SQLite-backed immutable revision snapshots.

    Editing is represented by creating a child revision. Approved and locked
    revisions cannot be overwritten; approval/lock transitions are recorded
    in metadata while the authored payload remains content-addressed.
    """

    def __init__(self, database: str | Path):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=15, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS director_revisions (
                    revision_id TEXT PRIMARY KEY,
                    intent_id TEXT NOT NULL,
                    parent_revision_id TEXT NULL REFERENCES director_revisions(revision_id),
                    status TEXT NOT NULL CHECK(status IN
                        ('draft','proposed','review_required','approved','locked','superseded')),
                    content_json TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    approved_at TEXT NULL,
                    approved_by TEXT NULL,
                    locked_at TEXT NULL,
                    tenant_id TEXT NULL,
                    project_id TEXT NULL
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(director_revisions)")}
            if "tenant_id" not in columns:
                db.execute("ALTER TABLE director_revisions ADD COLUMN tenant_id TEXT NULL")
            if "project_id" not in columns:
                db.execute("ALTER TABLE director_revisions ADD COLUMN project_id TEXT NULL")
            # Backfill project scope from immutable authored content. Legacy rows
            # remain tenant_id=NULL and are deliberately invisible to tenant APIs.
            rows = db.execute(
                "SELECT revision_id, content_json FROM director_revisions WHERE project_id IS NULL"
            ).fetchall()
            for row in rows:
                content = json.loads(row["content_json"])
                project_id = content.get("project_id")
                if isinstance(project_id, str) and project_id:
                    db.execute(
                        "UPDATE director_revisions SET project_id=? WHERE revision_id=?",
                        (project_id, row["revision_id"]),
                    )
            db.execute("CREATE INDEX IF NOT EXISTS idx_director_revisions_intent ON director_revisions(intent_id, created_at)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_director_revisions_scope ON director_revisions(tenant_id, project_id, status, created_at)")

    def create_revision(
        self, intent: dict[str, Any], *, created_by: str, tenant_id: str | None = None,
    ) -> RevisionRecord:
        if not created_by.strip():
            raise DirectorIntentError("created_by must not be empty")
        validate_director_intent(intent)
        if intent["status"] not in {"draft", "proposed", "review_required"}:
            raise DirectorIntentError("new revisions must start as draft, proposed, or review_required")
        revision_id = str(UUID(intent["revision_id"]))
        intent_id = str(UUID(intent["intent_id"]))
        parent_id = intent.get("parent_revision_id")
        if parent_id:
            parent_id = str(UUID(parent_id))
        content = dict(intent)
        project_id = content.get("project_id")
        if project_id is not None and (not isinstance(project_id, str) or not project_id.strip()):
            raise DirectorIntentError("project_id must be a non-empty string when provided")
        content["created_by"] = created_by
        content.setdefault("created_at", _now())
        serialized = _canonical(content)
        digest = _digest(serialized)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if parent_id:
                parent = db.execute(
                    "SELECT intent_id, tenant_id, project_id FROM director_revisions WHERE revision_id = ?", (parent_id,)
                ).fetchone()
                if parent is None:
                    raise DirectorIntentError(f"parent revision {parent_id} does not exist")
                if parent["intent_id"] != intent_id:
                    raise DirectorIntentError("parent revision belongs to a different intent")
                if parent["tenant_id"] != tenant_id or parent["project_id"] != project_id:
                    raise DirectorIntentError("parent revision belongs to a different tenant or project")
            db.execute("""
                INSERT INTO director_revisions
                (revision_id,intent_id,parent_revision_id,status,content_json,content_sha256,created_at,created_by,tenant_id,project_id)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                revision_id, intent_id, parent_id, content["status"], serialized, digest,
                content["created_at"], created_by, tenant_id, project_id,
            ))
        return self.get_revision(revision_id)

    def get_revision(self, revision_id: str, *, tenant_id: str | None = None, project_id: str | None = None) -> RevisionRecord:
        query = "SELECT * FROM director_revisions WHERE revision_id = ?"
        params: list[Any] = [revision_id]
        if tenant_id is not None:
            query += " AND tenant_id = ?"
            params.append(tenant_id)
        if project_id is not None:
            query += " AND project_id = ?"
            params.append(project_id)
        with self._connect() as db:
            row = db.execute(query, tuple(params)).fetchone()
        if row is None:
            raise KeyError(revision_id)
        content = json.loads(row["content_json"])
        return RevisionRecord(
            intent_id=row["intent_id"], revision_id=row["revision_id"],
            parent_revision_id=row["parent_revision_id"], status=row["status"],
            content=content, content_sha256=row["content_sha256"],
            created_at=row["created_at"], created_by=row["created_by"],
            approved_at=row["approved_at"], approved_by=row["approved_by"],
            locked_at=row["locked_at"], tenant_id=row["tenant_id"], project_id=row["project_id"],
        )

    def approve_revision(self, revision_id: str, *, approved_by: str, tenant_id: str | None = None, project_id: str | None = None) -> RevisionRecord:
        if not approved_by.strip():
            raise DirectorIntentError("approved_by must not be empty")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            query = "SELECT status FROM director_revisions WHERE revision_id = ?"
            params: list[Any] = [revision_id]
            if tenant_id is not None:
                query += " AND tenant_id = ?"
                params.append(tenant_id)
            if project_id is not None:
                query += " AND project_id = ?"
                params.append(project_id)
            row = db.execute(query, tuple(params)).fetchone()
            if row is None:
                raise KeyError(revision_id)
            if row["status"] not in {"draft", "proposed", "review_required"}:
                raise DirectorIntentError(f"cannot approve revision in status {row['status']!r}")
            db.execute(
                "UPDATE director_revisions SET status='approved', approved_at=?, approved_by=? WHERE revision_id=? "
                + ("AND tenant_id=? " if tenant_id is not None else "")
                + ("AND project_id=? " if project_id is not None else ""),
                (_now(), approved_by, revision_id, *([tenant_id] if tenant_id is not None else []), *([project_id] if project_id is not None else [])),
            )
        return self.get_revision(revision_id, tenant_id=tenant_id, project_id=project_id)

    def lock_revision(self, revision_id: str, *, tenant_id: str | None = None, project_id: str | None = None) -> RevisionRecord:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            query = "SELECT status FROM director_revisions WHERE revision_id = ?"
            params: list[Any] = [revision_id]
            if tenant_id is not None:
                query += " AND tenant_id = ?"
                params.append(tenant_id)
            if project_id is not None:
                query += " AND project_id = ?"
                params.append(project_id)
            row = db.execute(query, tuple(params)).fetchone()
            if row is None:
                raise KeyError(revision_id)
            if row["status"] != "approved":
                raise DirectorIntentError("only an approved revision can be locked")
            db.execute(
                "UPDATE director_revisions SET status='locked', locked_at=? WHERE revision_id=? "
                + ("AND tenant_id=? " if tenant_id is not None else "")
                + ("AND project_id=? " if project_id is not None else ""),
                (_now(), revision_id, *([tenant_id] if tenant_id is not None else []), *([project_id] if project_id is not None else [])),
            )
        return self.get_revision(revision_id, tenant_id=tenant_id, project_id=project_id)

    def list_approved_revisions(
        self, *, tenant_id: str, project_id: str, shot_id: str | None = None,
    ) -> list[RevisionRecord]:
        """List only approved/locked revisions owned by the exact tenant/project."""
        if not tenant_id or not project_id:
            raise DirectorIntentError("tenant_id and project_id are required")
        with self._connect() as db:
            rows = db.execute(
                "SELECT revision_id, content_json FROM director_revisions "
                "WHERE tenant_id=? AND project_id=? AND status IN ('approved','locked') "
                "ORDER BY created_at DESC, rowid DESC",
                (tenant_id, project_id),
            ).fetchall()
        records = []
        for row in rows:
            content = json.loads(row["content_json"])
            if shot_id is not None and content.get("shot_id") != shot_id:
                continue
            records.append(self.get_revision(
                row["revision_id"], tenant_id=tenant_id, project_id=project_id
            ))
        return records

    def list_revisions(self, intent_id: str) -> list[RevisionRecord]:
        with self._connect() as db:
            ids = db.execute(
                "SELECT revision_id FROM director_revisions WHERE intent_id=? ORDER BY rowid",
                (intent_id,),
            ).fetchall()
        return [self.get_revision(row["revision_id"]) for row in ids]


    def create_child_revision(
        self, parent_revision_id: str, intent: dict[str, Any], *, created_by: str
    ) -> RevisionRecord:
        """Create a new immutable child snapshot, binding its parent explicitly."""
        parent = self.get_revision(parent_revision_id)
        child = dict(intent)
        if child.get("project_id") not in {None, parent.project_id}:
            raise DirectorIntentError("child revision cannot change project ownership")
        child["project_id"] = parent.project_id
        child["intent_id"] = parent.intent_id
        child["parent_revision_id"] = parent.revision_id
        return self.create_revision(child, created_by=created_by, tenant_id=parent.tenant_id)

    def diff_revisions(self, before_revision_id: str, after_revision_id: str) -> list[RevisionChange]:
        """Return a deterministic leaf-level JSON diff between two revisions."""
        before = self.get_revision(before_revision_id).content
        after = self.get_revision(after_revision_id).content
        changes: list[RevisionChange] = []

        def walk(left: Any, right: Any, path: str) -> None:
            if isinstance(left, dict) and isinstance(right, dict):
                for key in sorted(set(left) | set(right)):
                    escaped = str(key).replace("~", "~0").replace("/", "~1")
                    child_path = f"{path}/{escaped}"
                    if key not in left:
                        changes.append(RevisionChange(child_path, None, right[key]))
                    elif key not in right:
                        changes.append(RevisionChange(child_path, left[key], None))
                    else:
                        walk(left[key], right[key], child_path)
            elif isinstance(left, list) and isinstance(right, list):
                limit = max(len(left), len(right))
                for index in range(limit):
                    child_path = f"{path}/{index}"
                    if index >= len(left):
                        changes.append(RevisionChange(child_path, None, right[index]))
                    elif index >= len(right):
                        changes.append(RevisionChange(child_path, left[index], None))
                    else:
                        walk(left[index], right[index], child_path)
            elif left != right:
                changes.append(RevisionChange(path or "/", left, right))

        walk(before, after, "")
        return changes

    def verify_integrity(self, revision_id: str) -> bool:
        record = self.get_revision(revision_id)
        return _digest(_canonical(record.content)) == record.content_sha256
