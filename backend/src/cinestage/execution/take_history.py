"""Append-only, shot-scoped generation take history.

A take is the immutable record of one provider attempt for one shot. New retries
append new rows; they never overwrite the previous prompt, references, or output.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TakeStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NEEDS_REVIEW = "needs_review"


class TakeReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    asset_id: str = Field(min_length=1)
    version_id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ShotTake(BaseModel):
    """Immutable provenance for one generated take of one canonical shot."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    take_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    tenant_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    episode_id: str = Field(min_length=1)
    shot_id: str = Field(min_length=1)
    generation_job_id: str = Field(min_length=1)
    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    attempt_number: int = Field(ge=1)
    status: TakeStatus
    prompt: str = Field(min_length=1)
    prompt_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    negative_prompt: str = ""
    prompt_recipe_id: str | None = None
    prompt_recipe_version: int | None = Field(default=None, ge=1)
    style_bible_id: str | None = None
    style_bible_version: int | None = Field(default=None, ge=1)
    workflow_id: str | None = None
    workflow_version: int | None = Field(default=None, ge=1)
    references: tuple[TakeReference, ...] = ()
    output_uri: str | None = None
    output_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    provider_job_id: str | None = None
    retry_of_take_id: str | None = None
    failure_code: str | None = None
    failure_detail: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("created_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_provenance(self):
        actual = hashlib.sha256(self.prompt.encode("utf-8")).hexdigest()
        if actual != self.prompt_sha256:
            raise ValueError("prompt_sha256 does not match the exact prompt text")
        if (self.prompt_recipe_id is None) != (self.prompt_recipe_version is None):
            raise ValueError("prompt recipe ID and version must be supplied together")
        if (self.style_bible_id is None) != (self.style_bible_version is None):
            raise ValueError("style bible ID and version must be supplied together")
        if (self.workflow_id is None) != (self.workflow_version is None):
            raise ValueError("workflow ID and version must be supplied together")
        if self.status == TakeStatus.SUCCEEDED and not self.output_uri:
            raise ValueError("successful takes require an output URI")
        if self.status == TakeStatus.FAILED and not (self.failure_code or self.failure_detail):
            raise ValueError("failed takes require a failure code or detail")
        if self.output_uri:
            parsed = urlparse(self.output_uri)
            if parsed.scheme not in {"asset", "https"}:
                raise ValueError("output_uri must use asset:// or HTTPS")
            if parsed.scheme == "https" and (not parsed.netloc or parsed.username or parsed.password):
                raise ValueError("output_uri must be a safe HTTPS URL")
        if len({ref.asset_id for ref in self.references}) != len(self.references):
            raise ValueError("reference asset IDs must be unique within a take")
        return self


class TakeHistoryConflict(RuntimeError):
    """A take retry key was reused with different immutable provenance."""


class ShotTakeStore:
    """SQLite append-only take ledger with tenant/project scoped reads."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        if self.database != ":memory:":
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
        return db

    def _initialize(self):
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS shot_takes (
                    take_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    episode_id TEXT NOT NULL,
                    shot_id TEXT NOT NULL,
                    generation_job_id TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    retry_of_take_id TEXT,
                    created_at TEXT NOT NULL,
                    record_json TEXT NOT NULL,
                    UNIQUE(tenant_id, project_id, generation_job_id, attempt_number)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_shot_takes_scope
                ON shot_takes(tenant_id, project_id, episode_id, shot_id, created_at)
            """)

    @staticmethod
    def _canonical(record: ShotTake) -> str:
        return json.dumps(record.model_dump(mode="json"), sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False)

    def append(self, take: ShotTake) -> tuple[ShotTake, bool]:
        """Append a take. Exact duplicate submissions are idempotent; conflicts fail."""
        canonical = self._canonical(take)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("""
                SELECT record_json FROM shot_takes
                WHERE tenant_id=? AND project_id=? AND generation_job_id=? AND attempt_number=?
            """, (take.tenant_id, take.project_id, take.generation_job_id,
                  take.attempt_number)).fetchone()
            if existing:
                db.rollback()
                if existing["record_json"] != canonical:
                    raise TakeHistoryConflict(
                        "generation job attempt already has a different immutable take record"
                    )
                return ShotTake.model_validate_json(existing["record_json"]), False

            if take.retry_of_take_id:
                parent = db.execute("""
                    SELECT tenant_id, project_id, episode_id, shot_id
                    FROM shot_takes WHERE take_id=?
                """, (take.retry_of_take_id,)).fetchone()
                if parent is None:
                    db.rollback()
                    raise ValueError("retry_of_take_id does not identify an existing take")
                if (parent["tenant_id"], parent["project_id"], parent["episode_id"], parent["shot_id"]) != (
                    take.tenant_id, take.project_id, take.episode_id, take.shot_id
                ):
                    db.rollback()
                    raise ValueError("a retry must remain in the same tenant, project, episode, and shot")

            db.execute("""
                INSERT INTO shot_takes(
                    take_id, tenant_id, project_id, episode_id, shot_id,
                    generation_job_id, attempt_number, retry_of_take_id,
                    created_at, record_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (
                take.take_id, take.tenant_id, take.project_id, take.episode_id,
                take.shot_id, take.generation_job_id, take.attempt_number,
                take.retry_of_take_id, take.created_at.isoformat(), canonical,
            ))
            db.commit()
        return take, True

    def list_shot_takes(self, *, tenant_id: str, project_id: str,
                        episode_id: str, shot_id: str) -> tuple[ShotTake, ...]:
        """List only the exact authorized project/episode/shot scope."""
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT record_json FROM shot_takes
                WHERE tenant_id=? AND project_id=? AND episode_id=? AND shot_id=?
                ORDER BY created_at, attempt_number, take_id
            """, (tenant_id, project_id, episode_id, shot_id)).fetchall()
        return tuple(ShotTake.model_validate_json(row["record_json"]) for row in rows)

    def get(self, *, tenant_id: str, project_id: str, take_id: str) -> ShotTake | None:
        """Fetch a take only within its tenant and project boundary."""
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT record_json FROM shot_takes
                WHERE tenant_id=? AND project_id=? AND take_id=?
            """, (tenant_id, project_id, take_id)).fetchone()
        return ShotTake.model_validate_json(row["record_json"]) if row else None
