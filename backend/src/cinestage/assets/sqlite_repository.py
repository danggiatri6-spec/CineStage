"""Transactional SQLite Asset Bible repository for local and single-node deployments.

The repository serializes revision checks and writes in one BEGIN IMMEDIATE
transaction. It is safe across independent processes sharing the same SQLite
database file; it is not a substitute for a managed distributed database in a
multi-region deployment.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .bible import AssetBible
from .repository import AssetBibleConflictError, AssetBibleNotFoundError


class SQLiteAssetBibleRepository:
    """Tenant/project-scoped Asset Bible persistence with transactional CAS."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database == ":memory:":
            raise ValueError("SQLiteAssetBibleRepository requires a file-backed database")
        Path(self.database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_bibles (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    bible_id TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK(revision >= 1),
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (tenant_id, project_id, bible_id)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_asset_bibles_tenant_project
                ON asset_bibles(tenant_id, project_id, updated_at)
            """)

    @staticmethod
    def _validate_scope(tenant_id: str, project_id: str, bible_id: str) -> None:
        if any(not isinstance(value, str) or not value.strip()
               for value in (tenant_id, project_id, bible_id)):
            raise ValueError("tenant_id, project_id and bible_id must be non-empty strings")

    def get(self, *, tenant_id: str, project_id: str, bible_id: str) -> AssetBible:
        self._validate_scope(tenant_id, project_id, bible_id)
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT payload_json, revision FROM asset_bibles
                WHERE tenant_id=? AND project_id=? AND bible_id=?
            """, (tenant_id, project_id, bible_id)).fetchone()
        if row is None:
            raise AssetBibleNotFoundError(bible_id)
        bible = AssetBible.model_validate_json(row["payload_json"])
        if (bible.project_id != project_id or bible.bible_id != bible_id
                or bible.revision != row["revision"]):
            raise IOError("stored Asset Bible identity or revision does not match its database key")
        return bible

    def save(
        self,
        bible: AssetBible,
        *,
        tenant_id: str,
        project_id: str,
        expected_revision: int,
    ) -> AssetBible:
        self._validate_scope(tenant_id, project_id, bible.bible_id)
        if bible.project_id != project_id:
            raise ValueError("Asset Bible project_id does not match authenticated project")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        if bible.revision != expected_revision + 1:
            raise ValueError("saved Asset Bible revision must increment exactly once")

        payload = bible.model_dump_json()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT revision FROM asset_bibles
                WHERE tenant_id=? AND project_id=? AND bible_id=?
            """, (tenant_id, project_id, bible.bible_id)).fetchone()
            current_revision = row["revision"] if row is not None else 0
            if current_revision != expected_revision:
                db.rollback()
                raise AssetBibleConflictError(
                    f"Asset Bible revision conflict: expected {expected_revision}, found {current_revision}"
                )
            if row is None:
                db.execute("""
                    INSERT INTO asset_bibles
                    (tenant_id, project_id, bible_id, revision, payload_json)
                    VALUES (?, ?, ?, ?, ?)
                """, (tenant_id, project_id, bible.bible_id, bible.revision, payload))
            else:
                cursor = db.execute("""
                    UPDATE asset_bibles
                    SET revision=?, payload_json=?, updated_at=CURRENT_TIMESTAMP
                    WHERE tenant_id=? AND project_id=? AND bible_id=? AND revision=?
                """, (
                    bible.revision, payload, tenant_id, project_id,
                    bible.bible_id, expected_revision,
                ))
                if cursor.rowcount != 1:
                    db.rollback()
                    raise AssetBibleConflictError("Asset Bible changed during transactional save")
            db.commit()
        return bible
