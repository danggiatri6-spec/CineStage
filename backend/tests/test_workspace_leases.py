from datetime import datetime, timedelta, timezone

import pytest

from cinestage.execution.workspace_leases import (
    SQLiteWorkspaceLeaseStore, WorkspaceLeaseConflict,
)


def test_workspace_lease_acquire_renew_release_and_monotonic_fence(tmp_path):
    store = SQLiteWorkspaceLeaseStore(tmp_path / "leases.sqlite")
    first = store.acquire("tenant", "project", "worker-a", lease_seconds=60)
    store.assert_current(first)
    renewed = store.renew(first, lease_seconds=90)
    assert renewed.fencing_token == first.fencing_token
    store.assert_current(renewed)
    store.release(renewed)

    second = store.acquire("tenant", "project", "worker-b", lease_seconds=60)
    assert second.fencing_token > first.fencing_token
    with pytest.raises(WorkspaceLeaseConflict, match="stale"):
        store.renew(first)
    with pytest.raises(WorkspaceLeaseConflict, match="another worker"):
        store.release(first)
    store.assert_current(second)


def test_workspace_lease_prevents_concurrent_owner(tmp_path):
    store = SQLiteWorkspaceLeaseStore(tmp_path / "leases.sqlite")
    lease = store.acquire("tenant", "project", "worker-a")
    with pytest.raises(WorkspaceLeaseConflict, match="already leased"):
        store.acquire("tenant", "project", "worker-b")
    store.release(lease)
    assert store.acquire("tenant", "project", "worker-b").worker_id == "worker-b"


def test_workspace_lease_validation(tmp_path):
    store = SQLiteWorkspaceLeaseStore(tmp_path / "leases.sqlite")
    with pytest.raises(ValueError, match="tenant_id"):
        store.acquire("", "project", "worker")
    with pytest.raises(ValueError, match="positive integer"):
        store.acquire("tenant", "project", "worker", lease_seconds=0)
