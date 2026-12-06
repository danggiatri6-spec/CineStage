"""Background lease renewal for synchronous, potentially long provider calls."""
from __future__ import annotations

from threading import Event, Thread
from typing import Any


class LeaseHeartbeat:
    """Keep a worker lease alive while a synchronous provider call is in flight.

    A heartbeat failure is retained on the guard. The store remains the authority:
    subsequent state transitions still verify lease ownership transactionally.
    """

    def __init__(self, store: Any, job_id: str, worker_id: str, lease_seconds: int):
        if lease_seconds < 1:
            raise ValueError("lease_seconds must be positive")
        self.store = store
        self.job_id = job_id
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.interval_seconds = max(0.1, lease_seconds / 3)
        self._stop = Event()
        self._thread: Thread | None = None
        self.error: Exception | None = None

    def __enter__(self) -> "LeaseHeartbeat":
        self._thread = Thread(target=self._run, name=f"cinestage-lease-{self.job_id}", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0, self.interval_seconds + 0.5))

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                self.store.heartbeat(self.job_id, self.worker_id, self.lease_seconds)
            except Exception as exc:
                self.error = exc
                self._stop.set()
                return
