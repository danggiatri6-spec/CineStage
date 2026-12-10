# Persistent Job Store

The first desktop/MVP persistence adapter is `JsonFileJobStore`. It writes a versioned snapshot using a temporary file followed by rename, creates parent directories, and uses restrictive file permissions where supported. The orchestrator reloads jobs and idempotency keys from the store on startup and saves after every state mutation.

This adapter is intentionally single-process. It is suitable for local development and a single desktop worker, not concurrent cloud workers: it does not provide cross-process transactions, row-level locking, distributed claims, or crash-safe multi-writer coordination. Cloud deployments must implement the same `load()` / `save(snapshot)` contract with a transactional database and atomic job claiming. Never store provider credentials in job records.
