"""Heartbeat guard for a fenced cloud-workspace lease.

This is deliberately separate from the execution-job heartbeat: the two leases
protect different resources and both must remain current during workspace work.
"""
from __future__ import annotations

from threading import Event, Lock, Thread

from .workspace_leases import SQLiteWorkspaceLeaseStore, WorkspaceLease


class WorkspaceLeaseHeartbeat:
    """Renew one workspace lease while a synchronous workspace operation runs.

    The store remains authoritative. Call assert_healthy() before publishing or
    committing any workspace result; a heartbeat error is never swallowed.
    """

    def __init__(self, store: SQLiteWorkspaceLeaseStore, lease: WorkspaceLease,
                 *, lease_seconds: int = 120):
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or lease_seconds < 3:
            raise ValueError("lease_seconds must be an integer of at least 3")
        self.store = store
        self.lease_seconds = lease_seconds
        self.interval_seconds = max(0.1, lease_seconds / 3)
        self._lease = lease
        self._lock = Lock()
        self._stop = Event()
        self._thread: Thread | None = None
        self.error: Exception | None = None

    @property
    def lease(self) -> WorkspaceLease:
        with self._lock:
            return self._lease

    def renew_now(self) -> WorkspaceLease:
        """Perform one synchronous renewal; useful at explicit phase boundaries."""
        with self._lock:
            if self.error is not None:
                raise RuntimeError("workspace lease heartbeat has failed") from self.error
            try:
                self._lease = self.store.renew(self._lease, lease_seconds=self.lease_seconds)
            except Exception as exc:
                self.error = exc
                self._stop.set()
                raise
            return self._lease

    def assert_healthy(self) -> None:
        if self.error is not None:
            raise RuntimeError("workspace lease heartbeat has failed") from self.error
        self.store.assert_current(self.lease)

    def __enter__(self) -> "WorkspaceLeaseHeartbeat":
        if self._thread is not None:
            raise RuntimeError("workspace lease heartbeat cannot be entered twice")
        self._thread = Thread(target=self._run, name="cinestage-workspace-lease", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0, self.interval_seconds + 0.5))

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                self.renew_now()
            except Exception as exc:
                self.error = exc
                self._stop.set()
                return
