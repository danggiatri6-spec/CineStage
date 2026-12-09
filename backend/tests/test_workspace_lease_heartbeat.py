import pytest

from cinestage.execution.workspace_lease_heartbeat import WorkspaceLeaseHeartbeat
from cinestage.execution.workspace_leases import (
    SQLiteWorkspaceLeaseStore, WorkspaceLeaseConflict,
)


def test_workspace_heartbeat_renews_and_keeps_fencing_token(tmp_path):
    store = SQLiteWorkspaceLeaseStore(tmp_path / "leases.sqlite")
    lease = store.acquire("tenant", "project", "worker", lease_seconds=3)
    heartbeat = WorkspaceLeaseHeartbeat(store, lease, lease_seconds=3)

    renewed = heartbeat.renew_now()

    assert renewed.fencing_token == lease.fencing_token
    assert renewed.expires_at >= lease.expires_at
    heartbeat.assert_healthy()
    store.release(renewed)


def test_workspace_heartbeat_fails_closed_after_lease_is_stolen(tmp_path):
    store = SQLiteWorkspaceLeaseStore(tmp_path / "leases.sqlite")
    lease = store.acquire("tenant", "project", "worker-a", lease_seconds=3)
    heartbeat = WorkspaceLeaseHeartbeat(store, lease, lease_seconds=3)
    store.release(lease)
    replacement = store.acquire("tenant", "project", "worker-b", lease_seconds=3)

    with pytest.raises(WorkspaceLeaseConflict):
        heartbeat.renew_now()
    with pytest.raises(RuntimeError, match="heartbeat has failed"):
        heartbeat.assert_healthy()
    store.assert_current(replacement)


def test_workspace_heartbeat_rejects_invalid_lease_duration(tmp_path):
    store = SQLiteWorkspaceLeaseStore(tmp_path / "leases.sqlite")
    lease = store.acquire("tenant", "project", "worker")
    with pytest.raises(ValueError, match="at least 3"):
        WorkspaceLeaseHeartbeat(store, lease, lease_seconds=2)
