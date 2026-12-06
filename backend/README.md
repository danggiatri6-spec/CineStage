# CineStage backend

Python 3.11+. Install development dependencies with `pip install -e ".[dev]"` and run `pytest`.

## Director Plan Compiler

`cinestage.director.plan_compiler.compile_director_plan()` is a pure, side-effect-free compiler. It accepts a DirectorIntent, immutable AssetSnapshot, versioned ProviderCapabilities and CompilationRequest. It returns a provider-neutral DirectorPlan plus route-specific PromptPackages. It does not call a model, enqueue a job, or spend credits.

- **keyframe** compiles a keyframe-only package independently of video capability.
- **video** compiles a complete-video package independently of keyframes.
- **hybrid** compiles both routes; Animation Stage is optional and explicitly requested.
- Capability mismatches are structured findings. Hard constraints and immutable asset bindings are not silently discarded.

Every PromptPackage records the intent revision/hash, asset snapshot ID/version/hash, provider/model/capability version, compiler/template version, structured parameters, asset versions and prompts.

## Director Execution Engine

The `cinestage.execution` package turns an already compiled, route-specific PromptPackage into a persistent job. It provides:

- SQLite-backed jobs, immutable input snapshots and SHA-256 input fingerprints.
- Idempotent creation: the same key and same request returns the original job; reusing a key with different input is rejected.
- Atomic worker claims with leases, attempt history, retry scheduling, terminal states and audit events.
- Provider-neutral `GenerationProvider` protocol and a deterministic `MockGenerationProvider`.
- Explicit authorization gate: `ExecutionService.create_job(..., user_authorized=True)` must be called only after the product has captured a deliberate user confirmation. A false or missing authorization is rejected.
- Provider/model identity and enabled route are checked against the compiled package before job creation.

Example:

```python
from cinestage.execution import ExecutionService, JobStore, MockGenerationProvider

store = JobStore("data/cinestage-jobs.sqlite3")
provider = MockGenerationProvider()
service = ExecutionService(store, {provider.provider_id: provider})

job, created = service.create_job(
    execution_plan=compiled_plan.model_dump(mode="json"),
    route="video",
    idempotency_key="user-action-unique-id",
    user_authorized=True,  # only after an explicit user confirmation
)
if created:
    result = service.run_one("local-worker-1")
```

The mock provider performs no network calls. Real provider adapters must implement submit/poll/cancel and must make submit idempotent using the supplied idempotency key. Never place provider credentials or raw secrets in job snapshots.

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

The compile endpoint is preview-only. The execution engine is currently a backend service/library, not exposed as a public job-creation endpoint. This is deliberate: before adding HTTP job creation, CineStage must resolve the approved/locked revision from the trusted RevisionStore and bind the authorization confirmation to the exact plan hash, user, route and cost estimate. A client-supplied `status` field is never proof of approval.

Run tests with `pytest` from `backend/`.
