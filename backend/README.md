# CineStage backend

Python 3.11+. Install development dependencies with pip install -e ".[dev]" and run pytest.

## Director Plan Compiler

cinestage.director.plan_compiler.compile_director_plan() is a pure, side-effect-free
compiler. It accepts an approved/locked DirectorIntent revision, an immutable
AssetSnapshot, a versioned ProviderCapabilities declaration and a CompilationRequest.
It returns a provider-neutral DirectorPlan plus route-specific PromptPackages.
It does not call a model, enqueue a job, or spend credits.

### Independent production routes

- keyframe: compiles a keyframe-only PromptPackage; it does not require video capability.
- video: compiles a complete-video PromptPackage; it does not require keyframes.
- hybrid: compiles both independent routes. Animation Stage is optional and appears
  only when explicitly requested.
- Capability mismatches are structured findings. Unsupported hard intent, missing
  immutable asset bindings, scope mismatches and impossible duration/format requests
  block production or require director review; the compiler never silently rewrites
  hard constraints.

Every PromptPackage records exact intent revision and SHA-256, asset snapshot ID/version
and SHA-256, provider/model/capability version, compiler version, prompt-template version,
structured task parameters, asset versions and exact prompts. The neutral plan is
retained independently from provider-specific packages.

Compilation is not authorization to generate. The generation/job layer must obtain
explicit user authorization before submitting any paid model request.


## HTTP API

Install the backend and start the local API:

```bash
cd backend
python -m pip install -e ".[dev]"
cinestage-api
```

The development server binds to `127.0.0.1:8000`.

- `GET /health`: process health.
- `POST /api/v1/director/compile`: validate a DirectorIntent and compile a provider-neutral plan with route-specific PromptPackages.
- `GET /docs`: interactive OpenAPI documentation.

The compile endpoint is a planning/preview boundary only. It does not submit jobs,
call image/video providers, spend credits, or treat a client-supplied status field
as an authoritative approval record. A production job service must load the
immutable revision from the trusted RevisionStore and verify its effective
approval/lock metadata before accepting a PromptPackage for generation.
