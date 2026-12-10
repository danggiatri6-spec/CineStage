"""Tenant/project-scoped SQLite persistence for scene continuity packages."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from cinestage.execution.scene_continuity import ScenePackage


class SceneConflictError(RuntimeError):
    pass


class SceneNotFoundError(LookupError):
    pass


class SQLiteSceneRepository:
    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA foreign_keys=ON")
        if self.database != ":memory:":
            db.execute("PRAGMA journal_mode=WAL")
        return db

    def _initialize(self):
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS scene_packages (
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    scene_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    package_json TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, project_id, scene_id)
                )
            """)

    @staticmethod
    def _validate_scope(tenant_id: str, project_id: str, scene_id: str):
        if not all(isinstance(v, str) and v.strip() for v in (tenant_id, project_id, scene_id)):
            raise ValueError("tenant_id, project_id and scene_id are required")

    def create(self, package: ScenePackage, *, tenant_id: str, project_id: str) -> int:
        self._validate_scope(tenant_id, project_id, package.scene.scene_id)
        encoded = package.model_dump_json()
        with closing(self._connect()) as db:
            try:
                db.execute(
                    "INSERT INTO scene_packages VALUES(?,?,?,?,?)",
                    (tenant_id, project_id, package.scene.scene_id, 1, encoded),
                )
            except sqlite3.IntegrityError as exc:
                raise SceneConflictError("scene_id already exists in this project") from exc
        return 1

    def get_record(self, *, tenant_id: str, project_id: str, scene_id: str) -> tuple[ScenePackage, int]:
        self._validate_scope(tenant_id, project_id, scene_id)
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT revision, package_json FROM scene_packages WHERE tenant_id=? AND project_id=? AND scene_id=?",
                (tenant_id, project_id, scene_id),
            ).fetchone()
        if row is None:
            raise SceneNotFoundError(scene_id)
        package = ScenePackage.model_validate_json(row["package_json"])
        if package.scene.scene_id != scene_id:
            raise IOError("stored scene identity does not match its repository key")
        return package, int(row["revision"])

    def get(self, *, tenant_id: str, project_id: str, scene_id: str) -> ScenePackage:
        return self.get_record(tenant_id=tenant_id, project_id=project_id, scene_id=scene_id)[0]

    def save(self, package: ScenePackage, *, tenant_id: str, project_id: str,
             expected_revision: int) -> int:
        self._validate_scope(tenant_id, project_id, package.scene.scene_id)
        if expected_revision < 1:
            raise ValueError("expected_revision must be at least 1")
        encoded = package.model_dump_json()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT revision FROM scene_packages WHERE tenant_id=? AND project_id=? AND scene_id=?",
                (tenant_id, project_id, package.scene.scene_id),
            ).fetchone()
            if row is None:
                db.rollback()
                raise SceneNotFoundError(package.scene.scene_id)
            if int(row["revision"]) != expected_revision:
                db.rollback()
                raise SceneConflictError(
                    f"scene revision conflict: expected {expected_revision}, found {row['revision']}"
                )
            next_revision = expected_revision + 1
            db.execute(
                "UPDATE scene_packages SET revision=?, package_json=? WHERE tenant_id=? AND project_id=? AND scene_id=?",
                (next_revision, encoded, tenant_id, project_id, package.scene.scene_id),
            )
            db.commit()
        return next_revision
