# Implementation Status Ledger

**Audit date:** 2026-12-11  
**Audited development branch:** `work/first-frame-review-workspace`  
**Audited branch HEAD:** `0555f6cb58061af8584d63ed261d0656d946ad52`  
**Related pull request:** [PR #42](https://github.com/danggiatri6-spec/CineStage/pull/42)  
**Status meaning:** “Implemented” means code and/or tests exist in the cited development lineage; it does not mean production deployment or full acceptance. “Verified” is reserved for checks actually observed on the stated commit. “Not demonstrated” means the repository evidence reviewed here does not establish the capability.

> This is a point-in-time engineering ledger, not a product-completion claim. Re-audit source, tests, CI, deployment configuration and real provider behavior before changing a status.

## 1. Current branch and CI facts

- PR #42 is **open and Draft**, with base `work/multi-reference-first-frame` and head `work/first-frame-review-workspace`.
- PR #42 is stacked on PR #41, which in turn depends on PR #40. It must not be merged independently into `main`.
- The documentation-index commits are present on the PR #42 head. The current-head CI query for `0555f6c` returned four completed successful workflows:
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/48740640334)
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/48740640390)
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/48740640352)
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/48740640350)
- These CI results verify the configured workflow suites on this commit. They do not prove live ComfyUI/LTX connectivity, cloud deployment, production load behavior, or completed film delivery.
- The historical [Integration Gap Audit](40_INTEGRATION_GAP_AUDIT.md) was written against `feature/director-core-v1` at `4b713de` on 2026-12-09. Its broad product-gap findings remain useful, but its branch/commit scope is not identical to this PR #42 head.

## 2. Capability ledger

| Area | Evidence in the reviewed development lineage | Status and boundary |
|---|---|---|
| CelStudio native foundation | Pinned upstream runtime, native project/Series/Episode APIs, Stage preview and bridge documentation; backend/frontend test workflows | **Foundation integrated; production acceptance incomplete.** Do not equate preview or smoke tests with finished film rendering. |
| Director Intent / execution-plan compilation | Typed Director contracts, revision-scoped plan compilation, provider capability catalogue and PR #42 workspace flow | **Backend path and review UI implemented in this PR lineage.** Full screenplay-to-finished-film acceptance is not demonstrated. |
| Native animation / Puppet / IK | Native bridge and calibrated IK subset documented in the integration audit | **Partial supported subset.** Unsupported rig constraints and projection cases still require explicit review; full acting/camera/lighting mapping is not established. |
| Asset Bible and immutable references | Versioned assets, approved references, snapshots, content-addressed local media and tenant/project-scoped routes | **Core workflow implemented.** Local JSON/media adapters are not distributed cloud storage. |
| Structured prompts and provider-neutral compilation | Structured prompt compiler and Director-to-prompt bridge PRs in the development lineage | **Compiler seams and contracts implemented.** Do not claim lossless conversion of every Director intent or verified model-quality outcomes. |
| ComfyUI first-frame composition | Renderer adapter, server-owned workflow contract, trusted reference resolver and review API | **Adapter and trust boundary implemented; live renderer execution not demonstrated.** Deployment must supply a reviewed workflow, queue/history executor, authenticated uploads and durable output persistence. |
| First-frame approval and LTX handoff | Tenant-scoped review ledger, explicit approval, opaque token digest persistence, server-side authorization binding and LTX model selection | **Implemented and CI-verified on PR #42 head.** A live configured ComfyUI + LTX inference run is not demonstrated. |
| Generated video provenance | Job output provenance includes provider/model/route, input and prompt hashes, Director revision, AssetSnapshot, optional style-bible/first-frame references, pending-review state | **Implemented in the PR lineage.** Pending review is not approval or generation authorization. |
| Generated-video retrieval | Authenticated video endpoint with range-capable storage contract and 206/416 behavior; frontend authenticated preview | **API range path exists.** The current frontend preview fetches the MP4 into a Blob, so it can still buffer the complete file in browser memory. |
| Keyframe import from generated video | Tenant-scoped route verifies job provenance and output digest, extracts JPEG, stores unapproved Asset Bible reference; frontend exposes timestamp/role/view controls | **Implemented with regression coverage and latest-head CI.** This is not streaming extraction: accepted MP4s are still read in full before in-process FFmpeg. |
| FFmpeg isolation | No-shell invocation, timeout and byte limits, JPEG validation, oversized-source preflight where store supports `video_size` | **Defensive bounds exist; production sandboxing is incomplete.** `-fs` and application-level limits are not a substitute for a resource-isolated worker. |
| Tenant isolation / authorization | OIDC configuration requirements, principal-scoped routes, tenant/project ownership columns, approval and execution checks, tenant-scoped idempotency migration | **Important controls implemented.** Production security still depends on correct deployment wiring, database configuration, secret management and integration tests. |
| Durable multi-worker execution | SQLite job/approval stores, leases and local adapters documented in the lineage | **Local durable primitives exist; distributed production semantics not demonstrated.** Multi-process atomicity, cloud object storage, worker recovery and operational deployment need dedicated verification. |
| Real image generation provider | Generic provider contracts and ComfyUI renderer seam | **Not demonstrated end-to-end.** No verified live production image-generation vertical slice is claimed. |
| Real video generation provider | LTX adapter, output downloader and handoff contracts | **Adapter exists; live production inference not demonstrated.** Credentials, vendor transport behavior, queue reconciliation and real generated outputs require configured integration tests. |
| Scorpio AI | Reserved adapter seam | **Not implemented as a live provider.** Keep fail-closed until its official API contract and authentication are verified. |
| Vision / continuity QC | Review concepts, continuity contracts and some validation primitives | **Partial.** A complete evidence-producing multimodal QC pipeline is not demonstrated. |
| Editorial / final delivery | Canonical editorial data model and native render capabilities | **Incomplete.** Full non-destructive take selection, audio/subtitle finishing, reliable assembly, packaging and export acceptance are not demonstrated. |
| Desktop installer / cloud SaaS deployment | PC/cloud runtime architecture and bootstrap seams | **Architecture and adapters exist; deployable product not demonstrated.** Windows packaging, cloud infrastructure, shared storage, monitoring, backup/restore and operational runbooks remain. |

## 3. PR #42-specific workflow evidence

The current PR #42 lineage includes:

1. A first-frame review workspace that displays the composed preview, source-reference provenance, locked facts and prohibited changes.
2. Explicit authenticated approval; the browser does not authoritatively supply media URI, digest, asset/version identity or approval state.
3. Server-side Director revision selection and execution-plan compilation from an approved/locked revision, Asset Bible snapshot and registered provider/model capability.
4. LTX authorization bound to the approved first frame, trusted revision and shot; client-supplied approval descriptors are not authoritative.
5. Generated-video output provenance with `pending_review` lifecycle state.
6. Authenticated MP4 preview and explicit creator-selected keyframe import into an editable Asset Bible version.
7. Imported keyframes remain unapproved and require the existing review action.
8. Duplicate keyframe import retries are intended to be idempotent for identical bytes and identical role/view; conflicting role/view reuse is rejected.

Latest-head CI is green as recorded above. This confirms the configured automated checks, not a live vendor run or the complete acceptance workflow.

## 4. Release blockers before calling this a usable production MVP

### P0 — prove one complete generation vertical slice

- Configure and contract-test one real image-generation path and one real video-generation path against their current official APIs.
- Exercise credential injection, submit, poll, cancel, timeout reconciliation, idempotency, retries and normalized artifact persistence.
- Keep paid API calls out of CI; use deterministic test doubles there and a separately controlled integration environment for live tests.
- Demonstrate keyframe-only and video-only flows independently; neither may be forced through the other.

### P0 — finish production storage and worker boundaries

- Replace local JSON/media adapters with transactional, tenant-aware repositories and shared object storage for multi-user/multi-worker deployment.
- Make idempotency and asset-reference uniqueness atomic across processes.
- Implement bounded staging/streaming or a resource-isolated keyframe worker; accepted MP4s currently still materialize in application memory.
- Provide authenticated, range-capable browser playback without requiring the frontend to download the entire video into a Blob. Do not put long-lived bearer tokens in media URLs.

### P0 — complete end-to-end creator workflow

- Demonstrate screenplay/Director authoring → plan inspection → asset pinning → cost/permission approval → provider execution → take review → continuity review → selected-take assembly.
- Add operator visibility for worker health, provider failures, retries, cancellation, stuck jobs and recovery after restart.
- Preserve the three independent routes: keyframe-first, video-first and optional Director hybrid.

### P1 — complete film delivery and desktop/cloud operations

- Finish non-destructive editorial, audio, subtitles, export and packaging.
- Add reproducible Windows desktop packaging and a cloud deployment profile using the same project/timeline contracts.
- Add backup/restore, monitoring, audit retention, secrets rotation, resource quotas and a demo-project acceptance suite.

## 5. Acceptance gates

Do not label CineStage a production MVP until one reproducible demo project proves all of the following:

1. An existing CelStudio project/Series/Episode loads and edits without losing inherited assets or unknown fields.
2. Director intent compiles and the native bridge preview renders through the pinned CelStudio runtime.
3. Keyframe-only generation completes through a live image provider, is reviewed, and persists an immutable artifact with provenance.
4. Video-only generation completes through a live video provider without requiring a keyframe or Stage guide.
5. Hybrid generation uses the same pinned asset snapshot and treats Stage guidance as optional input.
6. Authorization, cost approval, queueing, polling, cancellation, retry and restart recovery are exercised.
7. Continuity findings are tied to reviewable evidence and a human can accept/reject generated takes.
8. An approved-take assembly/export is produced and every input is traceable.

A green unit-test suite, frontend build, adapter contract or PR merge alone is not sufficient evidence for these gates.

## 6. Update protocol

For every status change, record:

- branch and exact commit SHA;
- source files and public API/contract involved;
- tests added/changed and exact CI run URLs;
- whether verification used a mock, local runtime, staging service or live vendor;
- storage/worker assumptions and known limits;
- whether the behavior is user-accessible in the desktop/cloud UI;
- remaining acceptance criteria.

Prefer the labels **Not started / Contract only / Implemented locally / CI verified / Staging verified / Live integration verified / Production accepted**. Never collapse these distinct states into a single “done”.


## 7. Asset Bible transactional SQLite adapter (2026-12-11)

- Added `backend/src/cinestage/assets/sqlite_repository.py` with tenant/project/Bible composite primary key, file-backed SQLite WAL mode, `BEGIN IMMEDIATE`, transactional revision compare-and-swap, and a second conditional update guard.
- Added `backend/tests/test_sqlite_asset_repository.py` for round-trip persistence, stale revision rejection, tenant/project isolation, invalid revision contracts, and two independent repository instances racing to update the same revision.
- The adapter explicitly rejects `:memory:`: each operation uses a separate connection, so an ordinary in-memory database would not provide persistent shared state across calls.
- Commits: `c8cf546` (adapter), `bc1c018` (tests), `7ecacd0` (file-backed database guard), `f3db139` (guard test).
- **Integration boundary:** this adds a new repository implementation but does not silently change the app factory's default repository or migrate existing JSON data. Deployment wiring and an explicit JSON-to-SQLite migration remain separate work.
- **Verification:** no GitHub Actions runs were returned yet for current head `f3db1392c456139587c8f04330f4f5a995c97daf`; the new code and tests are therefore pending CI. Do not mark this adapter CI-verified until the backend workflow completes.
- **Operational boundary:** SQLite WAL is appropriate for a local/single-node shared database file. It is not a distributed database and should not be placed on an arbitrary network filesystem as a multi-node coordination mechanism.
