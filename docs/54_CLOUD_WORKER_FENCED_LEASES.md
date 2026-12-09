# Cloud Worker Fenced Workspace Leases

## Scope

CineStage now defines a durable SQLite reference implementation for workspace
leases. It is suitable for desktop/single-host execution and deterministic
integration tests. It is **not** a distributed lock service for multi-host
production workers.

## Lease lifecycle

`SQLiteWorkspaceLeaseStore` provides:

- `acquire(tenant_id, project_id, worker_id)`: atomically claims one project
  workspace and issues a monotonically increasing integer fencing token.
- `renew(lease)`: renews only while the exact worker/token pair is current
  and the lease has not expired.
- `assert_current(lease)`: rejects expired or superseded leases.
- `release(lease)`: deletes only the exact worker/token pair; stale workers
  cannot release a successor's lease.

Each project has a durable fence counter. Expired leases can be replaced, but
the next owner receives a strictly greater token. This prevents an old worker
from being mistaken for the current owner after lease expiry.

## Publication rule

Workspace publication adapters must accept the integer fencing token from the
current lease and enforce it at the storage commit boundary. A worker should
call `assert_current` before expensive publication and the storage adapter
must independently reject stale tokens when atomically committing the new
manifest. A preflight check alone is not sufficient because a lease can expire
between checking and committing.

## Production cloud requirements

A multi-host deployment must replace the SQLite reference coordinator with a
shared transactional implementation (for example a database row with
conditional updates or a dedicated coordination service). The object store
must persist the highest accepted fencing token per tenant/project and reject
any publish whose token is lower than that value. Lease acquisition and
manifest publication must be atomic with respect to the same fence authority.

No S3/Azure/GCS endpoint, credentials, or production object-store integration
is claimed by this implementation.
