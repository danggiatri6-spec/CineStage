# Workspace lease heartbeat guard

WorkspaceLeaseHeartbeat is the long-operation companion to
SQLiteWorkspaceLeaseStore. It renews the exact immutable lease identity while a
synchronous workspace phase is running, retains renewal failures, exposes the
latest renewed lease, and provides assert_healthy() for explicit phase-boundary
checks.

The execution-job lease and workspace lease are separate fencing domains. A
worker that owns one does not implicitly own the other. Any future cloud
workspace executor must:

1. acquire a workspace lease after claiming the durable job;
2. keep both job and workspace heartbeats alive during materialization/render;
3. call assert_healthy() immediately before publication;
4. pass the current fencing token to CloudWorkspaceStore.publish;
5. require the storage adapter to atomically reject stale fencing tokens at the
   manifest commit boundary; and
6. release the workspace lease in a finally path.

NOT YET INTEGRATED: the current ExecutionService.run_one executes provider
submission/polling jobs and has no cloud-workspace materialize/render/publish
lifecycle. This helper does not pretend otherwise. The SQLite lease store is
still a single-host/reference adapter, not a multi-host production coordinator.
