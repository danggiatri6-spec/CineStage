# CineStage backend

Python 3.11+. Install development dependencies with `pip install -e ".[dev]"` and run `pytest`.

## Director Plan Compiler

`cinestage.director.plan_compiler.compile_director_plan()` is a pure, side-effect-free compiler. It accepts a DirectorIntent, immutable AssetSnapshot, versioned ProviderCapabilities and CompilationRequest. It returns a provider-neutral DirectorPlan plus route-specific PromptPackages. It does not call a model, enqueue a job, or spend credits.

- **keyframe** compiles a keyframe-only package independently of video capability.
- **video** compiles a complete-video package independently of keyframes.
- **hybrid** compiles both routes; Animation Stage is optional and explicitly requested.
- Capability mismatches are structured findings. Hard constraints and immutable asset bindings are not silently discarded.

## Director Execution Engine

The `cinestage.execution` package provides SQLite jobs, immutable input snapshots, idempotency, atomic worker claims, leases, retry history, audit events, a provider-neutral `GenerationProvider` protocol and a deterministic `MockGenerationProvider`.

The legacy boolean-only `create_job(..., user_authorized=True)` path is disabled. Production job creation uses `issue_authorization` and `create_authorized_job`: the service resolves the Director revision from the trusted `RevisionStore`, verifies its content hash and approved/locked status, and binds a short-lived one-time receipt to user, revision hash, complete execution-plan hash, route, provider/model and estimated cost. Receipt consumption and job insertion occur in one SQLite `BEGIN IMMEDIATE` transaction. A receipt cannot be reused for another user, plan, route, model or cost; an exact idempotent replay returns only the job created by that same receipt. Receipts expire after a short configurable window (300 seconds by default, capped at 900 seconds); only a SHA-256 digest is persisted, while the opaque token is returned once to the trusted caller.

## Scorpio AI API reservation

CineStage now reserves a dedicated provider adapter with the stable provider ID `scorpio_ai`:

```python
from cinestage.execution import ScorpioAIConfig, ScorpioAIProvider

scorpio = ScorpioAIProvider(ScorpioAIConfig.from_env())
# Register only after the official Scorpio AI API contract is implemented:
providers = {"scorpio_ai": scorpio}
```

Environment variables (see `.env.example`):

- `CINESTAGE_SCORPIO_AI_ENABLED=false` — disabled by default.
- `SCORPIO_AI_API_BASE_URL=` — reserved base URL.
- `SCORPIO_AI_API_KEY=` — load from a secret manager in production; never commit it.
- `SCORPIO_AI_MODEL_ID=scorpio-ai-unconfigured` — replace with the vendor's exact model identifier.
- `SCORPIO_AI_TIMEOUT_SECONDS=60`.

**Important:** the vendor's actual endpoint paths, authentication header, request schema, response schema, task polling semantics and model IDs have not been supplied. The adapter deliberately does not guess them or send network requests. Enabling it without an implemented transport fails closed. Once the official API documentation or a working request example is available, implement the `ScorpioAITransport` contract in `execution/scorpio_ai.py`, add contract tests, and then enable it. The generic Director/Job layer will not need to change.

Never put API keys in PromptPackages, job snapshots, logs, source control or client-side code.

## HTTP API

Install and start the local planning API:

```bash
cd backend
python -m pip install -e ".[dev]"
cinestage-api
```

The development server binds to `127.0.0.1:8000`.

- `GET /health`: process health.
- `POST /api/v1/director/compile`: validate and compile a DirectorIntent.
- `GET /docs`: interactive OpenAPI documentation.

The compile endpoint is preview-only. Principal-scoped execution routes are mounted under `/api/v1/execution`: authorization issuance, job creation, list/detail, event history and cancellation. They fail closed with HTTP 401 until a server-side authenticator is installed, and with HTTP 503 until the execution service and trusted RevisionStore are injected into application state. A client-supplied `status` field is never proof of approval.

Run tests with `pytest` from `backend/`.


### Long-running provider jobs

Worker cycles do not equal generation attempts. After submit, CineStage persists the provider job ID. Pending provider states and transient poll errors schedule a later poll via `next_poll_at`; they do not consume the generation retry budget. Workers resume the same remote job after a poll lease expires. Only terminal generation failures consume a generation attempt.


### Worker leases and cancellation

`ExecutionService.run_one` runs a background `LeaseHeartbeat` during synchronous provider submit and poll calls, renewing the current worker lease every one-third of the configured lease duration. The store remains authoritative: heartbeat and state transitions verify current lease ownership, and cancellation prevents further renewal. Direct workers can also call `JobStore.heartbeat`. Cancellation persists a request before calling the provider adapter, then records the local terminal state. A provider cancellation error is retained for inspection rather than silently discarded. Cancellation and worker completion are guarded by database transactions to prevent both from winning.


### Execution identity and authentication boundary

The `cinestage.execution.principal` module now defines an immutable `ExecutionPrincipal` carrying `user_id`, `tenant_id`, `project_id`, roles and explicit scopes. Identity is resolved only through a server-installed `ExecutionAuthenticator`; `require_execution_principal()` fails closed when no adapter is configured and rejects dictionaries or other client-shaped identity claims. `require_execution_scope()` provides deny-by-default scope checks.

This is an authentication integration boundary, **not an implemented login system**. An OIDC/JWT adapter now performs signature and issuer/audience validation through JWKS, but no production issuer, tenant/project membership policy, or session lifecycle is configured by default. Do not expose execution endpoints until a production-grade authenticator is installed and job rows, receipts, reads, cancellation, retries and result access are all tenant/project scoped. Legacy lower-level store APIs that accept identity fields are internal persistence interfaces and must never be exposed directly to HTTP callers.


### Execution identity and tenant/project isolation

The execution service now requires a server-established `ExecutionPrincipal` for authorization issuance, receipt consumption, cancellation, and user-facing job reads. The principal supplies `user_id`, `tenant_id`, and `project_id`; callers cannot pass those identity fields as independent service arguments. The service enforces `execution:create`, `execution:read`, and `execution:cancel` scopes.

User-facing reads and cancellation must go through `ExecutionService.get_job`, `list_jobs`, and `cancel_job` with a trusted principal. The lower-level unscoped store methods remain internal/administrative and must never be exposed directly through HTTP handlers. Worker claim and lease operations remain system-side operations.

Existing jobs and receipts migrated from databases predating tenant/project columns retain NULL scope and are quarantined from principal-scoped reads. Do not bulk-assign legacy rows to a default tenant. The Execution HTTP API is mounted but fails closed until a production authenticator and execution services are installed. Configure issuer/audience/JWKS, authoritative tenant/project membership, and deployment security controls before public exposure.


### OIDC/JWT execution authentication

Install the optional cryptographic dependency:

```bash
python -m pip install -e ".[dev,oidc]"
```

The `OIDCJWTAuthenticator` validates bearer tokens with PyJWT and a cached JWKS resolver. It requires `exp`, `iat`, `iss`, `aud`, and `sub`; validates issuer and audience; permits only explicitly configured asymmetric algorithms; enforces HTTPS for JWKS; and maps trusted tenant/project, scopes and roles claims into an immutable `ExecutionPrincipal`.

Example application wiring (the deployment must provide its real issuer, audience, JWKS URL and trusted stores):

```python
from cinestage.execution import OIDCConfig, OIDCJWTAuthenticator

app.state.execution_authenticator = OIDCJWTAuthenticator(OIDCConfig(
    issuer="https://identity.example.com/",
    audience="cinestage-api",
    jwks_url="https://identity.example.com/.well-known/jwks.json",
    algorithms=("RS256",),
))
app.state.execution_service = execution_service
app.state.revision_store = revision_store
```

The sample domain is illustrative and is not a working identity provider. The authenticator trusts tenant/project claims only because they are signed by the configured issuer; production deployments must ensure the issuer derives those claims from an authoritative membership/authorization source. If the identity provider does not provide trustworthy project membership claims, install a custom `ExecutionAuthenticator` that performs that lookup before returning a principal. Do not accept tenant/project values from request bodies or unsigned headers.

Execution HTTP routes:
- `POST /api/v1/execution/authorizations`: issue a short-lived one-time authorization receipt for a compiled plan.
- `POST /api/v1/execution/jobs`: consume the receipt and atomically create the job.
- `GET /api/v1/execution/jobs` and `GET /api/v1/execution/jobs/{job_id}`: list and read jobs within the principal's project.
- `GET /api/v1/execution/jobs/{job_id}/events`: read scoped audit history.
- `POST /api/v1/execution/jobs/{job_id}/cancel`: request scoped cancellation.

The HTTP surface does not accept caller-supplied identity fields. All reads and mutations use the authenticated principal and service-level scope checks. This is an integration-ready OIDC adapter and API boundary, not a complete production identity deployment: provider configuration, tenant/project membership policy, secret management, TLS termination, rate limits, operational monitoring and deployment-specific security review remain required before exposing it publicly.
