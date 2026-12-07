"""Immutable job and attempt contracts."""
from __future__ import annotations
from datetime import datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NEEDS_REVIEW = "needs_review"

class JobAttemptStatus(str, Enum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"

class ExecutionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class JobAttempt(ExecutionModel):
    attempt_number: int = Field(ge=1)
    started_at: datetime
    finished_at: datetime | None = None
    provider_job_id: str | None = None
    status: JobAttemptStatus
    error: str | None = None
    output: dict[str, Any] | None = None
    estimated_cost: float | None = Field(default=None, ge=0)
    actual_cost: float | None = Field(default=None, ge=0)

class ExecutionJob(ExecutionModel):
    job_id: str
    tenant_id: str | None = None
    project_id: str | None = None
    idempotency_key: str
    route: str
    provider_id: str
    model_id: str
    status: JobStatus
    input_sha256: str
    input_snapshot: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    attempt_count: int = 0
    max_attempts: int = 3
    next_attempt_at: datetime | None = None
    next_poll_at: datetime | None = None
    cancel_requested: bool = False
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    provider_job_id: str | None = None
    output: dict[str, Any] | None = None
    error: str | None = None
    estimated_cost: float | None = Field(default=None, ge=0)
    actual_cost: float | None = Field(default=None, ge=0)
    attempts: tuple[JobAttempt, ...] = ()
