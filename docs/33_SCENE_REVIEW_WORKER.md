# Scene review worker integration contract

The scene-review pipeline is deliberately a separate task queue from provider
generation jobs. A generation job's provider/model state machine should not be
abused to represent CPU media analysis.

## Worker flow

1. A trusted repository claims a task and returns tenant/project scope, a
   server-resolved local input path, shot IDs and immutable Asset Bible snapshot.
2. The worker checks regular-file status and byte limits, then invokes the
   optional PySceneDetect/OpenCV CPU extractor with a bounded scene count.
3. A project-scoped publisher persists the contact sheet and returns a signed
   HTTPS URI. It must enforce tenant/project ownership, expiry and object size.
4. The injected remote VLM client reviews the contact sheet against the
   server-supplied immutable context. The URI host must be allow-listed.
5. The repository records the structured review result or a bounded failure.

## Deployment requirements

- Install `cinestage-backend[video]` only on CPU worker images that need it.
- Keep the repository and publisher implementations behind dependency
  injection. The interfaces in this module are contracts, not an implicit
  SQLite queue or public upload endpoint.
- Use separate CPU concurrency limits from GPU generation concurrency.
- Add lease renewal/heartbeat and idempotent completion in the concrete
  repository before production rollout. A worker crash after remote review
  may otherwise cause a repeated VLM call.
- The local input path must be resolved by trusted storage code, not accepted
  directly from a browser/API payload. Restrict it to the configured media
  mount in the deployment adapter.
- Persist reports as immutable review artifacts; do not auto-approve a take or
  mutate the Asset Bible from model output.
- This worker has no local model inference and makes no GPU calls. The VLM is
  supplied by a remote client adapter.

## Current implementation boundary

The worker orchestration and fake-based contract tests are implemented. A
durable task repository, project-scoped media publisher, concrete remote VLM
vendor adapter, lease heartbeat, and production API enqueue route remain to be
integrated. The worker must not be advertised as production-ready until those
adapters and failure/retry semantics are implemented and exercised.


## SQLite durable queue

`SQLiteSceneReviewTaskRepository` stores scene-review tasks in a queue separate
from generation jobs. It supports immutable task-ID idempotency, transactional
worker claims, expiring leases, lease renewal, scoped result reads, and bounded
retry attempts. A crashed worker's expired lease can be reclaimed; a task whose
final attempt expires is marked failed rather than remaining stuck in running.

Example:

```python
from cinestage.execution import SQLiteSceneReviewTaskRepository

repository = SQLiteSceneReviewTaskRepository(
    "var/cinestage/scene-review.sqlite3",
    max_attempts=3,
    retry_delay_seconds=15,
)
created, task_id = repository.enqueue(task)
claimed = repository.claim_next("cpu-worker-01", lease_seconds=300)
```

This is a single-node SQLite implementation, not a distributed SaaS queue.
The worker renews its lease during long CPU/VLM operations using the shared
lease-heartbeat guard; final state transitions still verify lease ownership transactionally. Production cloud
deployment still needs a shared transactional repository, authenticated enqueue
API, project-authorized media publisher, and concrete remote VLM adapter.
