"""Tenant/project-scoped authoritative dialogue-line registry."""
from __future__ import annotations

from contextlib import closing
import sqlite3
from pathlib import Path

from cinestage.editorial.dialogue import DialogueLine


class DialogueLineConflict(RuntimeError):
    """A line ID was reused with different content."""


class DialogueLineNotFound(KeyError):
    """No line exists in the authenticated project scope."""


class SQLiteDialogueLineStore:
    """Immutable local dialogue registry; cloud uses a shared transactional adapter."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS dialogue_lines (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    line_id TEXT NOT NULL,
                    line_json TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(tenant_id, project_id, line_id)
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def register(self, line: DialogueLine, *, tenant_id: str, project_id: str, created_by: str) -> dict:
        if not tenant_id.strip() or not project_id.strip() or not created_by.strip():
            raise ValueError("tenant, project and creator identity must not be blank")
        import hashlib
        canonical = line.model_dump_json()
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM dialogue_lines WHERE tenant_id=? AND project_id=? AND line_id=?",
                (tenant_id, project_id, line.line_id),
            ).fetchone()
            if row:
                if row["content_sha256"] != digest:
                    db.rollback()
                    raise DialogueLineConflict("line_id is already registered with different dialogue content")
                db.commit()
                return self._record(row)
            db.execute(
                """INSERT INTO dialogue_lines
                (tenant_id,project_id,line_id,line_json,content_sha256,created_by)
                VALUES(?,?,?,?,?,?)""",
                (tenant_id, project_id, line.line_id, canonical, digest, created_by),
            )
            row = db.execute(
                "SELECT * FROM dialogue_lines WHERE tenant_id=? AND project_id=? AND line_id=?",
                (tenant_id, project_id, line.line_id),
            ).fetchone()
            db.commit()
            return self._record(row)

    def get(self, line_id: str, *, tenant_id: str, project_id: str) -> DialogueLine:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM dialogue_lines WHERE tenant_id=? AND project_id=? AND line_id=?",
                (tenant_id, project_id, line_id),
            ).fetchone()
        if row is None:
            raise DialogueLineNotFound(line_id)
        return DialogueLine.model_validate_json(row["line_json"])

    @staticmethod
    def _record(row) -> dict:
        return {
            "line_id": row["line_id"], "content_sha256": row["content_sha256"],
            "created_by": row["created_by"],
            "line": DialogueLine.model_validate_json(row["line_json"]),
        }
