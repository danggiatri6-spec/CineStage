# Worker media resolver bootstrap

A worker process is a separate trust/runtime boundary. Calling
`configure_asset_services` in the API process does not configure workers.

Construct the worker's trusted repository and media-store adapters, create the
`ExecutionService`, then call:

```python
from cinestage.execution.worker_media import configure_worker_media_resolver

configure_worker_media_resolver(
    execution_service,
    repository=asset_bible_repository,
    media_store=asset_media_store,
)
```

Inject these environment variables from the deployment secret manager:

- `CINESTAGE_PROVIDER_MEDIA_PUBLIC_BASE_URL`: externally reachable HTTPS origin.
- `CINESTAGE_PROVIDER_MEDIA_SIGNING_SECRET_B64`: base64-encoded random secret,
  decoding to at least 32 bytes.
- `CINESTAGE_PROVIDER_MEDIA_TTL_SECONDS`: optional integer from 30 to 900;
  defaults to 300.

The repository, media store, public origin, and secret must match the API
deployment. Do not copy the secret into source control, job snapshots, logs, or
Asset Bible metadata. Partial configuration, malformed secrets, invalid TTLs,
and invalid origins fail during worker startup. If both required variables are
absent, the worker remains without a resolver; jobs containing reference images
will be rejected by the execution service rather than submitted without them.

This helper configures the resolver only. It does not create production-grade
shared storage: the local JSON repository and local media store remain
single-node adapters and must be replaced by shared transactional/object storage
adapters for multi-host deployments.
