# Branch Consolidation and Runtime Boundaries

**Status:** Proposed architecture decision; no branches are merged by this document.
**Audit date:** 2026-12-10

## Executive decision

Use `work/ai-video-control-pipeline` as the integration engineering baseline for the AI Director / provider execution track. Do not promote `mvp/release-candidate` wholesale over it: the release-candidate branch contains valuable native CelStudio MP4 export work, but the AI-video-control branch has newer Director compilation, control-manifest, prompt recipe, workflow-template, provider, continuity, and execution work. Preserve and selectively integrate the native export work from the release-candidate / native-offline-export line.

Keep the platform's runtime architecture in Python 3.11 + FastAPI, with React 18 + TypeScript frontend. Do not introduce a second Node.js generation service.

## Evidence checked

Repository branch enumeration returned 39 branch refs at audit time (not 30). Relevant branch tips:

- `work/ai-video-control-pipeline`: `10ec6cdf494e29b547e0da2696994e84a2ed09eb`
- `mvp/release-candidate`: `a84e2f1d2e98ef2aba841a149f9868b94907f894`
- `work/cloud-worker-storage`: `f4daf6f5416a9a7816581cdaf7c132ac687c9b93`
- `feature/desktop-cloud-deployment`: `0be67643738a683c10b7179a7a58aaeea74e4c43`
- `feat/prompt-engine-foundation`: `f3c47c17c11e552930da64e2854890c02ae8103c`

The AI-video-control branch contains 109 Python source files under `backend/src/cinestage`, 54 backend tests, Director intent schema/fixtures, and workflows for backend, frontend, and CelStudio native smoke. The release-candidate branch contains 97 Python source files, 48 backend tests, and an additional native MP4 workflow plus `celstudio/render_export.py`.

The platform backend package declares Python >=3.11, FastAPI, Pydantic v2, jsonschema, and Uvicorn. The frontend package declares React 18.3, TypeScript 5.7, and Vite 6.

## Existing Python capabilities — reuse, do not rewrite

The inspected `work/ai-video-control-pipeline` branch already contains:

- Asset Bible and immutable asset/media references.
- Director Intent models, validation, plan compilation, provider-neutral prompt packages, and AI control adapter.
- Reference prompt, prompt recipes, creative templates, and workflow template import.
- Provider protocol, capability registry, model-specific routing, and mock provider.
- SQLite `JobStore` with idempotency, input snapshots, attempts, event history, due-time polling, cancellation, and worker leases.
- `ExecutionService.run_one()` that submits a provider job, persists the provider job ID, performs one status poll per worker claim, and schedules the next poll while clearing the lease when the provider remains queued/running.
- Lease heartbeat during synchronous provider calls.
- Cross-shot identity/reference continuity validation.
- ComfyUI workflow JSON import as inert data, including node/dependency metadata and unresolved-node reporting.

Important distinction: `workflow_templates.py` is a safe workflow import/metadata boundary, **not** a ComfyUI execution adapter. No claim is made that Wan 2.2 or LTX-2.5 can already be executed through ComfyUI from this code.

The release-candidate branch contributes important native CelStudio MP4 export and integration work. It should be preserved and merged selectively after checking its dependency/runtime lock and tests against the chosen AI-video baseline.

## Runtime ownership decision

### Python backend owns state and execution

The following are server/runtime responsibilities and must have one implementation in Python:

- Generation job lifecycle, idempotency, attempts, retries, cancellation, leases, and recovery.
- Provider registration, capability negotiation, submit/poll/cancel transports, and provider credentials.
- Media upload/download, signed references, durable output storage, and asset registration.
- Server-authoritative asset snapshots and version pins.
- Execution audit events and authorization receipts.
- Automated continuity/QC orchestration and retake decisions.

The existing Python `ExecutionService` and `JobStore` are the source of truth. New provider adapters (including ComfyUI) should implement the existing `GenerationProvider` contract and be registered through `ProviderRegistry`.

### Prompt Engine becomes a stateless compilation package

Retain the useful concepts and schemas from `packages/prompt-engine`, but do not operate a second execution system.

Allowed responsibilities:
- Canonical shot/asset/template JSON Schemas and versioned examples.
- Deterministic, side-effect-free compilation from canonical shot + immutable asset snapshot + template into provider-neutral prompt packages.
- Template normalization, source provenance, confidence and human-review metadata.
- Optional browser/desktop preview compilation where it is useful; outputs must conform to the same schema and be reproducible.
- Shared fixtures and contract tests that compare Python and optional JS preview outputs.

Do not keep these Node modules as a parallel production runtime:
- `generation-orchestrator.js`, `generation-worker-runtime.js`
- `worker-coordinator.js`, `worker-result-bridge.js`, `provider-job-coordinator.js`
- `ltx-video-provider.js`, `ltx-job-store.js`, `ltx-media-uploader.js`
- `json-file-job-store.js`, `filesystem-output-store.js`

Their useful behavior should be reviewed and ported only when Python lacks it; otherwise mark them superseded and preserve historical source/provenance until the branch is retired. Do not delete them before parity review and test coverage.

The Node package must not create jobs, hold leases, call model providers, poll remote jobs, store provider credentials, or own durable media state.

## ComfyUI / open-model integration boundary

Implement `ComfyUIProvider` under `backend/src/cinestage/execution/providers/` (or the repository's established provider module layout after checking current package conventions). It should implement `GenerationProvider` and use the existing `ProviderRegistry` / capability negotiation.

Minimum adapter behavior:
1. Accept only a validated, versioned ComfyUI API workflow template and parameter bindings.
2. Validate graph node classes and required custom-node/model dependencies before submission.
3. Map CineStage prompt package, approved image references, seed, dimensions, duration, and frame-rate controls into declared workflow input ports; reject unknown or unsupported bindings.
4. Submit via ComfyUI's documented HTTP API and obtain a prompt/job identifier.
5. Poll status/history through the documented API; translate to normalized `ProviderStatus`.
6. Resolve output files through a configured media resolver and persist them into CineStage's durable asset store.
7. Support cancellation where the ComfyUI deployment/API actually supports it; otherwise report the limitation honestly.
8. Never execute imported workflow JSON locally as Python code. Treat custom nodes and model files as separately installed, allow-listed dependencies.

First end-to-end target: one approved image-to-video workflow using a known installed model (LTX-2.5 or Wan 2.2 only after confirming the actual workflow and node dependencies), with a stable approved scene reference, one worker submission, scheduled polling, durable video output, and shot-level result registration.

## Visual continuity QC extension

Extend the existing logical continuity validator with an optional post-generation QC stage, not by replacing it.

- Sample deterministic timestamps/frames from generated output.
- Run pluggable checks for face/character similarity, wardrobe/scene identity, flicker, distortion, and shot-to-shot visual consistency.
- Store model/version, thresholds, sampled timestamps, scores, and source output hash.
- Return structured findings with pass/review/retake states.
- Trigger retake through the existing execution job flow with a new attempt/derivation ID; never silently overwrite an approved take.
- Keep VLM judgments reviewable and distinguish machine score from human approval.

## Branch consolidation sequence

1. Freeze feature work that creates new execution queues/providers in Node.
2. Establish an integration branch from `work/ai-video-control-pipeline` and run its backend, frontend, and native smoke workflows.
3. Compare and selectively merge `mvp/release-candidate` / `feature/native-offline-export` native export changes, including required runtime lock/patches, API routes, tests, and workflows. Do not copy only the renderer without its runtime contract.
4. Review `work/cloud-worker-storage` and `feature/desktop-cloud-deployment` against Python JobStore, signed media, and worker contracts; merge only non-duplicate, tested deltas.
5. Port the Node Prompt Engine's missing *stateless* compiler/template capabilities into Python or a shared JSON Schema contract. Preserve Node code as a temporary reference until parity tests pass.
6. Add ComfyUIProvider using the existing Python provider protocol. Verify against an actual ComfyUI instance and a pinned workflow/model; mock tests alone do not establish media-generation success.
7. Run one end-to-end path: approved screenplay/Director Intent -> asset snapshot -> compiled prompt package -> ComfyUI submit/poll -> durable output -> visual QC -> editorial/native CelStudio export.
8. Only after integration CI and end-to-end evidence pass, close superseded stacked PRs and merge the consolidated release branch into `main`.

## Merge safeguards

- Do not merge 30+ branches directly into `main`.
- Do not merge `feat/prompt-engine-foundation` as a runtime service. Extract schemas, fixtures, prompt compiler behavior, and source registry as needed.
- Keep native animation and AI video as independent first-class routes; a video generation request must not be forced through keyframe rendering.
- Preserve all existing native CelStudio stage/puppet/timeline/audio capabilities.
- Preserve third-party source attribution, original prompt text, commit/version and license metadata in the research/template registry.
- Do not mark a branch integrated based only on file presence. Require passing tests and runtime evidence.

## Known verification limits at audit time

This was a source/branch-tree audit using GitHub contents and tree APIs. It did not execute repository tests locally. Branch Actions status, merge conflicts, exact merge-base ancestry, and actual ComfyUI/Wan/LTX media generation still require separate verification. This document is an architecture and consolidation proposal, not a claim that merges or provider execution have completed.

## Second audit delta — ancestry and CI evidence (2026-12-10)

A follow-up GitHub compare audit found that several stacked PR branches are not current descendants of their stated base branches. This changes the integration order: do not treat the PR stack as a clean linear chain.

Verified compare results at this audit point:

| Base | Head | Ahead | Behind | Interpretation |
|---|---|---:|---:|---|
| `feature/director-core-v1` | `mvp/release-candidate` | 113 | 0 | Release candidate is a clean descendant of the Director baseline. |
| `feature/director-core-v1` | `work/ai-video-control-pipeline` | 172 | 0 | AI execution is also a clean descendant of the same baseline. |
| `work/ai-video-control-pipeline` | `work/shot-take-history` | 5 | 80 | Take History branch is stale/diverged from its PR base. |
| `work/ai-video-control-pipeline` | `work/structured-prompt-compiler` | 8 | 80 | Prompt Compiler branch is stale/diverged from its PR base. |
| `work/structured-prompt-compiler` | `work/template-hub-foundation` | 40 | 0 | Template Hub foundation is a clean descendant of Prompt Compiler. |
| `work/template-hub-foundation` | `work/template-workflow-intelligence` | 128 | 0 | Template intelligence is a clean descendant of Template Hub foundation. |
| `work/template-workflow-intelligence` | `work/film-project-research-registry` | 7 | 91 | Research registry branch is stale/diverged from its PR base. |
| `work/real-production-e2e` | `work/audio-production-pipeline` | 95 | 0 | Audio production is a clean descendant of the real E2E branch. |

### Consequences

1. PR #30 and PR #31 must be rebased or otherwise reconciled with the current AI execution base before integration. Their current branch tips do not contain 80 commits that are already on the PR base. Review the four/seven-file deltas against the current base and resolve the workflow-file changes deliberately; do not merge the stale branch tip blindly.
2. PR #36 must be reconciled with the current Template Intelligence branch; it is 91 commits behind its stated base. Its research/composer additions are small, but its scene continuity delta needs conflict-aware review.
3. The PC release candidate and AI execution branches are sibling descendants of `feature/director-core-v1`, not one containing the other. Their integration requires an explicit merge-base conflict review. This is the main product integration junction.
4. The Template Hub / Template Intelligence line is internally linear. Its immediate CI blocker was independently identified as malformed literal backslash-n sequences in `backend/src/cinestage/execution/template_input_contracts.py` (Python SyntaxError during pytest collection).
5. That syntax defect was corrected on `work/template-workflow-intelligence` in commit `aafae7220f20303bfac4e4b33635491b18c3de37`. The resulting PR #35 check was queued as run `48488572219` at the time of this note. It is not yet a passing check; wait for the run and inspect any subsequent test failures.
6. The branch-specific backend workflow uses pull_request path filters, so the corrective commit is expected to be validated through PR #35's pull_request event. Do not infer a push check exists for every feature branch.

### Revised integration order

- Keep `mvp/release-candidate` and `work/ai-video-control-pipeline` as sibling inputs to a dedicated integration branch; neither should overwrite the other.
- Reconcile PR #30 and PR #31 against the current AI execution base before integrating Take History and Prompt Compiler.
- Integrate the linear Template Hub chain only after PR #35's backend tests pass; then reconcile PR #36 against the updated Template Intelligence base.
- Integrate audio from its clean E2E descendant only after verifying its runtime dependency and timeline API compatibility with the chosen integration branch.
- Preserve all PRs as open until the integration branch has passing CI and an actual end-to-end artifact. No merge was performed by this audit.
