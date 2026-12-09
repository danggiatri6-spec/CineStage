"""Portable execution-worker contract and desktop local worker loop.

The API creates and observes durable jobs. A worker process claims and advances
them independently. Cloud queue consumers can implement ExecutionBackend without
changing the API or Director workflow.
"""
from __future__ import annotations

from threading import Event
from typing import Protocol, runtime_checkable

from .models import ExecutionJob
from .service import ExecutionService


@runtime_checkable
class ExecutionBackend(Protocol):
    def run_once(self, worker_id: str) -> ExecutionJob | None:
        """Claim and advance at most one durable job; return None when idle."""
        ...

    def health(self) -> dict[str, object]:
        ...


class LocalExecutionBackend:
    """Desktop MVP worker using the existing transactional SQLite job store."""

    def __init__(self, service: ExecutionService, *, lease_seconds: int = 120,
                 poll_delay_seconds: int = 5):
        if lease_seconds < 3:
            raise ValueError("lease_seconds must be at least 3")
        if poll_delay_seconds < 1:
            raise ValueError("poll_delay_seconds must be positive")
        self._service = service
        self.lease_seconds = lease_seconds
        self.poll_delay_seconds = poll_delay_seconds

    def run_once(self, worker_id: str) -> ExecutionJob | None:
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise ValueError("worker_id must be a non-empty string")
        return self._service.run_one(
            worker_id, lease_seconds=self.lease_seconds,
            poll_delay_seconds=self.poll_delay_seconds,
        )

    def health(self) -> dict[str, object]:
        return {"backend": "local-sqlite", "available": True,
                "lease_seconds": self.lease_seconds,
                "poll_delay_seconds": self.poll_delay_seconds}


class ExecutionWorker:
    """Gracefully stoppable worker loop; safe to host outside the HTTP process."""

    def __init__(self, backend: ExecutionBackend, worker_id: str, *,
                 idle_wait_seconds: float = 1.0):
        if not worker_id or not worker_id.strip():
            raise ValueError("worker_id must be a non-empty string")
        if idle_wait_seconds <= 0:
            raise ValueError("idle_wait_seconds must be positive")
        self.backend = backend
        self.worker_id = worker_id
        self.idle_wait_seconds = idle_wait_seconds
        self._stop = Event()

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        while not self._stop.is_set():
            job = self.backend.run_once(self.worker_id)
            if job is None:
                self._stop.wait(self.idle_wait_seconds)
