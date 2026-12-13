# Implementation Status Ledger

**Audit date:** 2026-12-11  
**Audited development branch:** `work/first-frame-review-workspace`  
**Audited branch HEAD:** `0624185d8fb347c49cd3524b6bbd6a539ed400cc`  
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


## 8. Current-head verification and Asset Bible media consistency audit (2026-12-11)

### Current PR head

- PR #42 current head observed during this audit: `2618a976cd78e27244a35918bbca64dd3b280a96`.
- The four `pull_request` workflow runs associated with this exact head completed successfully:
  - Director Frontend: [48745685360](https://github.com/danggiatri6-spec/CineStage/actions/runs/48745685360)
  - First Frame Composer: [48745685338](https://github.com/danggiatri6-spec/CineStage/actions/runs/48745685338)
  - Frontend Build: [48745685373](https://github.com/danggiatri6-spec/CineStage/actions/runs/48745685373)
  - Director Core Backend Tests: [48745685462](https://github.com/danggiatri6-spec/CineStage/actions/runs/48745685462)
- This supersedes earlier statements in this ledger that CI for the SQLite repository commits was still pending. It verifies the configured CI workflows on this exact PR head only; it does not establish live vendor inference, cloud deployment, or production acceptance.
- PR #42 remains open and Draft, based on `work/multi-reference-first-frame`; it is stacked and must not be merged independently to `main`.

### Media write / metadata persistence audit

Reviewed:
- `backend/src/cinestage/assets/http_api.py`
- `backend/src/cinestage/assets/service.py`
- `backend/src/cinestage/assets/media.py`
- `backend/src/cinestage/assets/repository.py`
- `backend/src/cinestage/assets/sqlite_repository.py`
- `backend/tests/test_asset_http_api.py`
- `backend/tests/test_asset_media_service.py`

Observed write sequence:
1. The upload route loads the current Asset Bible.
2. `AssetMediaService.add_reference_image()` calls `store.put_image()` first. The local store writes a content-addressed file using a temporary file and atomic replacement.
3. The service constructs a new immutable Asset Bible value with the reference metadata.
4. The HTTP route then calls `repository.save()` to persist that new Bible revision.

This is not a cross-resource atomic transaction. If metadata persistence fails after the media write, the content-addressed object can remain without a metadata reference. The same digest may also be shared by another request, Bible, tenant or project, so deleting the object immediately on a failed metadata save would be unsafe.

### Required consistency design (not yet implemented)

- Do not attempt a pretend distributed transaction between the metadata database and media/object storage.
- Treat media objects as immutable, content-addressed blobs. Metadata references are the authoritative reachability roots.
- Add a durable upload/staging record with states such as `staged`, `committed`, and `expired`, scoped by tenant/project/Bible/asset/version and a stable upload idempotency key.
- Persist request fingerprints so a repeated key with identical bytes and semantic metadata returns the same result; reuse of the same key with different bytes or role/view must fail with HTTP 409.
- The metadata commit must atomically persist the new Bible revision and mark the corresponding staged media reference committed in the same database transaction. This requires a repository capability beyond the current two-method `get/save` protocol.
- Garbage collection must use a grace period and a durable reference/lease check. It must never delete an object merely because one request's metadata save failed; another scope may reference the same digest.
- For the existing local JSON repository, do not claim multi-process atomicity. A production multi-worker deployment needs a transactional database-backed reference ledger and shared object storage.
- No cleanup worker, transactional media-reference ledger, upload-idempotency table, or orphan collector is implemented by this audit. Existing API uploads can therefore leave unreachable content-addressed files on metadata-save failure. This is a known gap, not a verified fix.

### Next implementation slice

Implement a repository-level transactional media-reference ledger for the SQLite adapter first, with explicit methods to commit a Bible revision and its referenced digest set atomically. Add migration-safe schema initialization, tenant/project/Bible scoping, and tests for:
- metadata save failure leaves no committed media reference;
- same digest referenced by multiple Bible records remains live until every reference is removed;
- stale revision conflict does not commit a media reference;
- repeated idempotency key with a different request fingerprint conflicts;
- expired staged objects are collectible only after a grace period and a fresh reference scan.

Do not wire this SQLite-specific capability as the default application repository until startup configuration, migration, backup/restore, and the JSON-to-SQLite migration path are separately tested.


## 9. SQLite media reachability ledger implementation (2026-12-11)

- Extended `SQLiteAssetBibleRepository` with an `asset_media_references` table keyed by tenant/project/Bible/reference digest and a foreign key to the owning Bible row.
- Every successful Bible save now replaces that Bible's distinct media-reference set inside the same `BEGIN IMMEDIATE` transaction as the revision compare-and-swap. A stale revision conflict therefore cannot publish a new reachability record.
- Added tenant/project-scoped lookup methods and a global `is_media_referenced_anywhere()` lookup. Any future garbage collector for the shared content-addressed media root must use the global lookup, not a tenant-scoped query, because identical digest paths may be shared across tenants.
- Added an idempotent schema-initialization backfill that rebuilds the reachability index from existing persisted Bible payloads. Invalid legacy reference IDs fail closed rather than silently entering the index.
- Added tests for stale-CAS non-publication, multiple Bibles sharing one digest, cross-tenant global reachability, tenant/project isolation, and migration backfill.
- Commits: `29cfe3b` (transactional index), `ae404bb` (core tests), `2e1d5fa` (global lookup), `2daae7f` / `45b5557` (shared-digest tests), `29e6570` (migration backfill), `e2d7367` (backfill test).
- **Current verification:** latest PR #42 head observed is `e2d7367f2d6fbd8b749d8c4d3ef245e2548a83f4`. No workflow runs were returned yet for this exact head when queried; these changes are pending CI. The earlier four successful workflows apply to `2618a976`, not to these newer commits.
- **Important limit:** this is a transactional reachability index for the SQLite repository only. The application still defaults to the local JSON repository unless explicitly wired otherwise. The local JSON adapter has no cross-process transactional ledger.
- **Not implemented:** durable upload staging/idempotency records, a garbage-collection worker, grace-period leases, atomic object-store/database commit, or integration of the ledger into the HTTP upload route. Do not delete media objects based on this index until a collector has a safe staging/lease protocol and all metadata writers use the same transactional repository.


### CI feedback and fixture correction

- The first backend run containing the new reachability-index tests reported **519 passed, 11 skipped, 2 failed**. Both failures were in newly added test setup: one candidate revision was invalid before the intended CAS conflict, and one cross-tenant fixture had a Bible project ID inconsistent with the save scope.
- Corrected those fixtures in commit `942fe38`: the stale-CAS case now uses a valid one-step candidate revision, and the helper explicitly sets the Bible project ID for the second project.
- The corrected head's workflow run had not appeared at the time of this update. Do not treat the correction as verified until the backend workflow is green.


- The next backend run after the first fixture correction improved to **520 passed, 11 skipped, 1 failed**. The remaining failure was the same cross-project fixture pattern in the second half of the cross-tenant reachability test. Commit `169ddb9` now sets the matching project ID on that fixture as well. Verification for this latest code commit is pending a new backend workflow.


## 10. Durable media upload staging and API idempotency (2026-12-11)

### Implemented in PR #42 (pending CI)

- Added SQLite table `asset_media_uploads`, scoped by tenant/project/Bible/idempotency key, storing a request fingerprint, asset/version binding, media digest, role/view, state, and timestamps.
- `stage_media_upload()` persists an upload intent before the API invokes the media service to write the content-addressed image.
- Reusing the same key and identical request returns the existing state. Reusing it with a different fingerprint raises `AssetBibleConflictError` and the API responds HTTP 409.
- SQLite Bible save updates the matching staged upload intent to `committed` in the same transaction as the Bible revision and media-reference index. The matching includes asset, version, digest, role and view; a stale revision conflict leaves the intent staged.
- The authenticated reference-image upload route accepts the optional `Idempotency-Key` header. The fingerprint binds asset ID, version ID, digest, MIME type, role and view. Legacy callers without the header retain the existing behavior.
- Added repository tests for staged retry, fingerprint conflict, successful atomic commit and stale-CAS non-commit, plus an HTTP API test for durable retry and conflicting key reuse.
- Commits: `de8a7d9` (staging schema/API), `27c9bb4` (upload route integration), `faa120e` (repository tests), `4953c5e` (HTTP integration test).
- CI for `4953c5e` had not appeared when this section was written. Do not claim these latest changes are verified until all required workflows finish.

### Remaining limitations

- This upload staging capability is available only when the configured repository implements the SQLite staging API. The current local JSON repository does not; the HTTP route deliberately preserves compatibility when that capability is absent.
- Staged records are durable but there is not yet a lease renewal, expiration transition, cleanup worker, or object-store garbage collector. A failed upload may leave a staged record and an unreferenced content-addressed blob.
- The media bytes are still written before the Bible metadata transaction. The staging record makes the operation recoverable/auditable but does not make the filesystem and SQLite one atomic resource.
- Do not delete staged or unreferenced media automatically. The next slice must add lease/expiry semantics and a global-reference-aware collector, then prove it cannot delete media referenced by another tenant/project or by a concurrent upload.
- No automatic switch to SQLite, JSON-to-SQLite migration, shared cloud object storage, or production multi-worker deployment is included.


- CI feedback on the first staging implementation: backend reported **523 passed, 11 skipped, 2 failed**. The failures were test-fixture issues: the repository test staged `view="front"` while its Bible reference fixture used `view=None`, and the stale-CAS test supplied a candidate revision that failed the repository's one-step revision contract before reaching CAS.
- Corrected both in commit `f03e6cb`: the stage/reference view now matches, and the stale candidate has a valid next revision while still using an outdated expected revision. The next CI run is required to establish whether the code and API integration pass.



## 11. Upload lease expiry and non-destructive GC candidate discovery (2026-12-11)

- Extended the SQLite upload staging schema with `lease_expires_at` and `expired_at`; existing databases are migrated additively, with pre-existing staging rows receiving a one-hour lease from their original creation time.
- New staging intents receive a bounded lease (default one hour; accepted range 60 seconds to 24 hours). An identical retry renews the lease and clears the expiry marker; committed idempotency records remain committed.
- Bible-save promotion of a matching upload intent now requires an unexpired lease. The media-reference ledger is still updated atomically with the Bible revision, so a Bible reference remains globally reachable even if its upload intent has expired.
- Added `expire_stale_media_uploads()` to mark stale staged intents with an audit timestamp; it does not delete or mutate media objects.
- Added `list_collectible_media_candidates()` as a read-only/advisory discovery API. A digest is listed only after the grace period, when there is no global Asset Bible reference and no active staged lease for that digest. The grace period is measured from the latest expired staging attempt for a digest, so an old failed attempt cannot make a newer retry immediately collectible. The query is global across tenants/projects because the content-addressed object path may be shared.
- Added tests for grace-period gating, active lease protection for a shared digest, and a cross-tenant Bible reference blocking candidate discovery.
- Commits: `5b9156e` (lease schema, renewal, expiry and candidate query), `5468ec8` (candidate safety tests), `29312f0` (latest-expiry grace calculation), `356c411` (duplicate-attempt grace regression test).
- **Destructive collection is intentionally not implemented.** Candidate discovery is not a deletion authorization: a production collector must verify the stored object's bytes against the digest, obtain a storage-level deletion claim/lock, re-scan global references and active leases immediately before deletion, and coordinate with every writer. No media-store delete API, cross-process object claim, lease-renewal heartbeat during streaming, or worker is wired here.
- **Integration boundary remains:** SQLite staging is opt-in and the default JSON repository does not implement these methods. This does not establish cloud object storage or multi-worker safety.
- CI for the latest head is pending; do not label this slice CI-verified until all four PR workflows for the resulting head complete.


### GC grace-period regression correction (2026-12-11)

- The first CI run for the latest-expiry regression test exposed a SQL aggregation-order bug: filtering individual expired rows in `WHERE` before grouping allowed an older expired attempt to satisfy the grace period even when a newer attempt had only just expired.
- Corrected candidate selection to aggregate all expired staging attempts by digest first, then apply the grace-period threshold in `HAVING MAX(expired_at)`. This ensures the newest expired attempt controls eligibility.
- Regression evidence before fix: `528 passed, 11 skipped, 1 failed`; failure was `test_gc_grace_period_uses_latest_expiry_for_all_staged_attempts`.
- Fix commit: `2c95b75`. CI for this commit is running; no pass claim until completion.


- Follow-up CI for `2c95b75`: `526 passed, 11 skipped, 3 failed`; all three failures shared a query parameter-count mismatch introduced while moving the grace-period predicate from `WHERE` to `HAVING` (the SQL now has two placeholders but the parameter tuple still supplied three values). Corrected in `375124a`; rerun required.


## 12. Fenced SQLite media-GC claim lifecycle (2026-12-11)

- Added `asset_media_gc_claims` as a durable, digest-keyed claim table in the opt-in SQLite repository. Claims carry an opaque token, state and bounded lease expiry; an expired claim can be reclaimed by a later collector.
- `claim_collectible_media_candidate()` re-evaluates grace-period eligibility, global Bible reachability and active upload leases inside `BEGIN IMMEDIATE` before reserving a digest. Concurrent collectors cannot both acquire the same live claim.
- `stage_media_upload()` and `save()` now check for an active claim in their own write transaction. A new upload intent or Bible reference cannot pass the claim fence while the claim is live; callers receive a conflict and must retry after release.
- `release_media_gc_claim()` requires the matching claim token. Added regression tests for exclusive claims, upload fencing, Bible-reference fencing and successful writer retry after release.
- Commits: `a666880` (claim schema/lifecycle and writer fencing), `532e1c8` (concurrency/fencing tests).
- **Safety boundary:** this is a database-side coordination primitive for writers that all use this same SQLite repository/database. It is not a storage-level fencing token and does not make an object deletion safe by itself. There is still no media-store delete API, claim heartbeat/renewal, compare-and-delete operation, hash-verification worker, or crash-safe deletion state machine. Do not delete object bytes based on a claim alone.
- **Integration boundary:** SQLite remains opt-in; JSON repository writers do not participate in this claim fence. This does not establish multi-node/cloud coordination or production GC safety. Candidate discovery and claims remain non-destructive.
- CI for these commits is pending; do not mark this slice CI-verified until all required PR workflows complete.


### GC claim lease renewal (2026-12-11)

- Added `renew_media_gc_claim()` to the opt-in SQLite repository. Renewal is conditional on the digest, claim token, claimed state and an unexpired lease, all updated in one `BEGIN IMMEDIATE` transaction.
- An expired lease cannot be revived by its former owner. A worker that misses its lease must stop; a later collector may have reclaimed the digest.
- Added a regression test for successful owner renewal, rejection of a different token, and rejection after expiry.
- Commits: `798e4c7` (renewal API), `4226627` (tests).
- This is a database lease primitive only. It does not fence a paused process at the object-storage boundary: a stale worker could still perform an already-started filesystem/cloud delete after its lease expires. Therefore no delete API or automatic GC worker may call destructive storage operations until the store offers a cross-process compare-and-delete/fencing primitive shared by every writer, and crash-recovery semantics are tested.
- Verification: CI for the latest code commit is pending; do not mark this slice CI-verified until the backend and all required PR workflows finish.


### Local content-addressed upload integrity guard (2026-12-11)

- `LocalAssetMediaStore.put_image()` no longer treats an existing digest-named path as automatically valid. It rejects symlinks/non-regular files and recomputes SHA-256 before deduplicating.
- The same integrity check is repeated if another writer creates the destination between the initial existence check and publication.
- Added regressions for corrupted existing objects and symlink targets.
- Commits: `3bd5efe` (storage guard), `6476e20` (tests).
- This narrows silent corruption acceptance but is not a complete cross-process storage lock: path replacement can still race with readers, and no delete method is exposed. Destructive GC remains disabled until a storage-level atomic fencing design covers all writers and collectors.
- CI for the latest code commit is pending.


## 13. Local media read-path hardening (2026-12-11)

- `LocalAssetMediaStore.read()` now opens the digest path with `O_NOFOLLOW` where the platform provides it, then validates the opened file descriptor with `fstat()` before reading. Symlinks and non-regular objects are rejected rather than followed/read.
- Reads are bounded by the store's configured `max_bytes`, including a post-open size check and a bounded chunk loop. The SHA-256 digest is still recomputed over the bytes actually read.
- `exists()` uses `lstat()` and reports only regular-file paths; a symlink is not treated as an existing media object.
- Removed the unused `mimetypes` import.
- Added regressions for a symlinked digest path and a directory substituted for a media object.
- Commits: `541cb68` (read-path hardening), `dfa6fb8` (regression tests).
- CI for `dfa6fb8ea9c532f76b190004085da5d475b9a289` passed all four PR workflows: Director Core Backend Tests, First Frame Composer, Director Frontend and Frontend Build.
- **Security boundary:** `O_NOFOLLOW` is platform-dependent; platforms without it rely on available path/file checks and do not receive an equivalent race-free guarantee from this implementation. This is not a cross-process lock, parent-directory race solution, storage-level fencing token, or safe-delete primitive. No media deletion API or automatic collector is enabled.
- The JSON repository remains the default unless explicitly configured otherwise; SQLite staging/GC coordination is opt-in. No cloud object-store adapter or production multi-worker deployment is claimed.


## 14. Bounded media-read regression coverage and current-head verification (2026-12-11)

- Added regression coverage proving that `LocalAssetMediaStore.read()` rejects an object larger than the configured byte limit and rejects a regular file whose bytes no longer match its content-addressed digest.
- Test names: `test_read_rejects_object_that_exceeds_configured_limit` and `test_read_rejects_corrupted_regular_file`.
- Code/test commit: `b07ccfbc99e5dfa56d607939eb45d31af1a032b4`.
- Verified the exact current PR #42 HEAD with four completed successful workflows:
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/48784665305): success.
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/48784665252): success.
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/48784665281): success.
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/48784665206): success.
- PR #42 remains open and Draft, based on `work/multi-reference-first-frame`; it is stacked on PR #41 and must not be merged independently to `main`.
- These checks verify the configured CI suites on this exact commit. They do not demonstrate live ComfyUI/LTX inference, cloud deployment, production multi-worker safety, or safe media deletion.
- The implementation still has no storage-level cross-process fencing/compare-and-delete primitive. GC discovery and SQLite claims remain non-destructive; automatic deletion remains intentionally disabled.


## 15. Expired media-GC claim release fencing (2026-12-11)

- Fixed `SQLiteAssetBibleRepository.release_media_gc_claim()`: a claim can now be released only when the supplied token matches, the claim is still in `claimed` state, and its lease has not expired.
- Previously the SQL checked token and state but omitted the lease-expiry predicate. An expired owner could therefore mutate an expired claim before another collector reclaimed it, contrary to the documented lease contract.
- Added regression coverage to `test_gc_claim_renewal_requires_current_unexpired_owner`: after forcing the claim lease into the past, both release and renewal by the old owner must return false.
- Commits: `f629cf95764daf96f3c9f9e1687fa446b0f76f2b` (fix), `4daa014a652a65d78a538f1df64a3fbd47c60f33` (regression test and current PR HEAD).
- All four workflows for exact HEAD `4daa014a652a65d78a538f1df64a3fbd47c60f33` completed successfully:
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/48788470388): success.
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/48788470391): success.
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/48788470426): success.
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/48788470336): success.
- This closes the expired-owner release mutation gap at the SQLite repository API. It does not provide storage-level fencing against a paused worker already performing an object operation; no destructive media collector or delete API is enabled.
- PR #42 remains open and Draft, stacked on PR #41 via base `work/multi-reference-first-frame`; do not merge independently to `main`.


## 16. Descriptor-relative media read traversal (2026-12-11)

- `LocalAssetMediaStore.read()` and `exists()` now traverse the two digest shard directories through directory file descriptors. Each shard is opened with `O_DIRECTORY | O_NOFOLLOW`; the final object is opened/stat'ed relative to the verified parent descriptor.
- This closes the previously identified intermediate-directory symlink redirection gap for these read/existence operations, including a symlink that resolves to another location still inside the configured root.
- Added regression tests for a symlink substituted at the first shard directory. `read()` rejects the unsafe path; `exists()` reports it as absent. Missing/unsafe shard paths do not become readable objects.
- Commits: `63f90af7ba6dee3b5d5cd0cc33b6aaec5402f5c5` (descriptor-relative traversal), `64b2eb55f49babc9b9cc15b335f2473a8a859264` (initial tests), `fa9d5803843c4e22f6f0c538a16a9b6bce822409` (preserve exists semantics), `0624185d8fb347c49cd3524b6bbd6a539ed400cc` (final regression test).
- All four workflows for exact HEAD `0624185d8fb347c49cd3524b6bbd6a539ed400cc` passed:
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/48790283700): success.
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/48790283680): success.
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/48790283631): success.
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/48790283773): success.
- Platform boundary: this implementation fails closed where descriptor-relative `dir_fd`, `O_DIRECTORY`, or `O_NOFOLLOW` are unavailable. Windows support needs a dedicated reparse-point-safe implementation and has not been established by these Linux CI runs.
- Scope boundary: `put_image()` still uses path-based directory creation and replacement and is not yet protected against intermediate-directory replacement races. This work does not authorize destructive GC or prove storage-level fencing for stale workers.


## 17. Descriptor-relative immutable media writes (2026-12-12)

- `LocalAssetMediaStore.put_image()` now creates/opens the digest shard path through directory file descriptors and `O_DIRECTORY | O_NOFOLLOW`, rather than resolving attacker-replaceable intermediate shard paths during the object write.
- Upload staging files are created in the verified shard directory with exclusive/no-follow flags, written in bounded chunks, and fsynced before publication.
- Publication uses descriptor-relative hard-link creation as an atomic no-replace operation. If another writer wins the same digest race, the existing object is opened without following symlinks and its regular-file type, size limit, and SHA-256 are verified before the upload is treated as successful.
- Temporary staging cleanup is descriptor-relative. The implementation fails closed unless the platform advertises the required `dir_fd` and `follow_symlinks=False` capabilities for the relevant operations; this is not a Windows reparse-point-safe implementation.
- Added regression coverage for concurrent identical uploads creating one immutable object and rejection of a symlinked intermediate shard directory.
- Corrected PNG/JPEG signature byte literals after CI exposed a double-escaping regression; the current source validates actual binary signatures.
- Exact PR #42 HEAD `6238e0978377fb2f6a445b25c5e95acaa3bde387` completed all four PR workflows successfully:
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825244): success.
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825296): success.
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825278): success, 546 passed, 11 skipped, 2 warnings.
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825225): success.
- The backend warnings include Starlette/httpx TestClient deprecation and an existing pytest test returning a value; these did not fail the suite. GitHub Actions also reports Node.js 20 deprecation warnings for workflow actions.
- Remaining boundary: crash-left staging files have no safe automated reclamation protocol yet; age-only deletion is not authorized. This does not add a bytes-delete API, storage-level cross-process fencing, a destructive GC worker, cloud object-store semantics, or Windows-safe filesystem operations.
- PR #42 remains Draft and is stacked on PR #41 through base `work/multi-reference-first-frame`; do not merge it independently to `main`.


## 17. Descriptor-safe storage-root traversal (2026-12-12)

- Extended local media path hardening beyond the two content-addressed shard directories. `_open_root_directory()` now opens the filesystem root and walks every component of the configured absolute storage-root path using directory file descriptors with `O_DIRECTORY | O_NOFOLLOW`.
- The upload path creates missing root components through `mkdir(..., dir_fd=...)`; it no longer calls path-based `Path.mkdir(parents=True)` before opening the root. Read and write paths therefore reject a storage-root ancestor replaced by a symlink after store initialization.
- `read()` no longer performs a preliminary `Path.resolve()` traversal; it validates the digest and relies on descriptor-relative root/shard traversal before opening the object.
- Added regressions: `test_read_rejects_symlinked_storage_root_ancestor_after_initialization` and `test_upload_rejects_symlinked_storage_root_ancestor_after_initialization`.
- Commits: `8236c835` (root traversal), `b642a162` (descriptor lifecycle correction), `2b616be2` (read path uses descriptor traversal), `6238e097` (ancestor-symlink regressions; current PR #42 HEAD).
- All four workflows for exact HEAD `6238e0978377fb2f6a445b25c5e95acaa3bde387` completed successfully:
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825278): success.
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825225): success.
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825244): success.
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/48976825296): success.
- These are the configured CI workflows only. They do not establish Windows reparse-point safety, cloud object-store semantics, multi-host coordination, crash-safe staging cleanup, or permission to run destructive media GC.
- The implementation fails closed where descriptor-relative directory operations or no-follow flags are unavailable. Windows still requires a dedicated reparse-point-safe adapter and is not verified by these CI runs.



## 18. Staging unlink directory durability and exact-head CI (2026-12-13)

- After a successful descriptor-relative unlink of the temporary `.upload-*` staging entry, `LocalAssetMediaStore.put_image()` now fsyncs the already-open shard parent directory. This persists the directory-entry removal under the filesystem durability contract, rather than only persisting the staged file contents and final hard-link publication.
- Added `test_upload_fsyncs_shard_directory_after_staging_unlink` to assert that the directory fsync immediately follows successful staging unlink. The test wrapper preserves the platform's `os.supports_dir_fd` capability declaration so the test continues exercising the production fail-closed capability check.
- The first test attempt exposed a test instrumentation issue: monkeypatching `os.unlink` without updating `os.supports_dir_fd` caused the safe-write preflight to reject the wrapper. The current test fix adds the wrapper to the copied capability set; production storage logic is unchanged by that correction.
- Exact PR #42 HEAD `38b7185d225004c0e89f475c1da8881e41991bec` completed all four configured `pull_request` workflows successfully:
  - [Director Core Backend Tests](https://github.com/danggiatri6-spec/CineStage/actions/runs/49052016704): success, **550 passed, 11 skipped, 2 warnings**.
  - [First Frame Composer](https://github.com/danggiatri6-spec/CineStage/actions/runs/49052016696): success.
  - [Director Frontend](https://github.com/danggiatri6-spec/CineStage/actions/runs/49052016688): success.
  - [Frontend Build](https://github.com/danggiatri6-spec/CineStage/actions/runs/49052016681): success.
- The backend warnings are a Starlette/httpx TestClient deprecation and an existing pytest test returning a value; neither failed the suite.
- **Durability boundary:** this fsync covers normal successful staging-entry cleanup. It does not implement crash-recovery inventory, prove that all crash-left staging files can be safely reclaimed, or authorize age-only deletion. No media bytes delete API, storage-level cross-process fencing, or automatic GC worker is added.
- **Platform boundary:** the descriptor-relative implementation still fails closed where required `dir_fd`, `O_DIRECTORY`, `O_NOFOLLOW`, or no-follow hard-link capabilities are unavailable. These Linux CI runs do not establish Windows reparse-point safety.
- PR #42 remains open and Draft, based on `work/multi-reference-first-frame`; it is stacked on PR #41 and must not be merged independently to `main`.



## 19. Read-only staging-file inventory (2026-12-13)

- Added `StagingFileCandidate` and `LocalAssetMediaStore.inventory_staging_files(limit=1000)` to enumerate regular `.upload-*` entries through descriptor-relative directory handles.
- Traversal validates the two-level lowercase hexadecimal shard layout, opens each directory with `O_DIRECTORY | O_NOFOLLOW`, opens candidate files with `O_NOFOLLOW | O_NONBLOCK`, and uses `fstat()` to include regular files only. Symlinks, non-directories and entries that disappear during enumeration are skipped; unexpected filesystem errors fail closed.
- The result is a bounded tuple of relative path, byte size, nanosecond mtime, device and inode observations. The limit is constrained to an integer from 1 through 10,000.
- Added tests for read-only behavior, exclusion of symlinks/directories, metadata reporting, bounded results, invalid limits, fail-closed behavior when descriptor-based `scandir(fd)` is unavailable, and rejection of storage-root/shard symlink swaps.
- Initial inventory implementation commit: `1e699f395c6cdc1318d2805ac43d3acfa2218437`. Its four PR #42 workflows all passed: Director Core Backend Tests run `49053889649` (558 passed, 11 skipped, 2 warnings), Director Frontend `49053889653`, First Frame Composer `49053889647`, and Frontend Build `49053889640`.
- Documentation commit `fb7219f6fb69f4869e6f0613f26532e408925eee` also passed all four workflows: `49054575224`, `49054575236`, `49054575325`, and `49054575242`.
- Follow-up symlink-swap regression tests were added in commit `6f7403ce49b58d4869099046c9a459b5231fa10d`; CI for that newer test commit is pending. Do not extend the earlier CI result to the new tests until the latest head is green.
- **Safety boundary:** inventory is advisory only. A listed file may belong to an active writer; mtime, PID-shaped filename, inode and lease expiry do not prove writer death or grant deletion authority. No staging-file deletion, recovery worker, media bytes delete API, storage-level fencing or crash-safe reclamation protocol is introduced.
- **Platform boundary:** descriptor-relative scanning requires `os.scandir(fd)`, `dir_fd`, `O_DIRECTORY` and `O_NOFOLLOW`; unsupported platforms fail closed. Linux CI does not establish Windows reparse-point safety.



## 20. Upload/GC storage-level fencing design (2026-12-13)

- Added `docs/71_MEDIA_UPLOAD_GC_FENCING.md` in commit `3578f40bc931147696262b140f2b93409f332536`.
- The document records why SQLite lease expiry and GC claims do not revoke a paused writer's ability to resume filesystem operations, and defines the required storage-level exclusion, durable upload-attempt ID, monotonic fencing generation, writer/collector ordering, crash recovery and independent-process race tests.
- It explicitly treats the proposed local Linux per-digest OS lock as a candidate single-host profile only; advisory-lock cooperation, filesystem semantics and lock-object lifecycle must be proven before implementation. Multi-host filesystems and cloud object stores require their own conditional-operation adapters.
- **Status: design contract only.** No attempt-generation schema, storage lock, destructive delete API, staging cleanup worker or automatic GC has been implemented by this commit. Existing staging inventory and SQLite claims remain non-destructive.
- Exact PR #42 head is `3578f40bc931147696262b140f2b93409f332536`. The workflow-run query returned no `pull_request` runs at the time of this update; CI for this documentation commit is pending and is not claimed green.
- PR #42 remains open and Draft, stacked on PR #41 through base `work/multi-reference-first-frame`; do not merge it independently to `main`.



## 21. Durable upload attempt identity groundwork (2026-12-13)

- Added `attempt_id` and per-digest monotonic `fencing_generation` columns to SQLite upload intents, plus the `asset_media_fencing_generations` allocator table.
- Existing databases receive additive migration identities; the allocator is backfilled to at least the maximum persisted generation for each digest.
- A retry with a still-live lease retains its current attempt identity. A retry after lease expiry allocates a new random attempt ID and strictly higher digest generation instead of reviving the expired attempt.
- Added `media_upload_attempt()` to inspect the current durable identity and tests for live-retry identity stability and expired-retry generation advancement.
- Code commit: `2798194bcebbc4ccc1d5e8114780f04318e0eeef`; test commit: `3d02010e7c02f2b4721f5bb16fc549b8f08f173f`.
- **Important limitation:** the existing HTTP upload path does not yet pass this identity into the media store or validate it under a shared storage-level digest lock. This is identity bookkeeping only, not an effective filesystem fencing mechanism. No destructive GC or staging cleanup is enabled.
- CI for the current PR head is pending until GitHub Actions reports the workflows. Do not treat earlier green runs as verification of these commits.


### Attempt identity CI follow-up

- The first CI for implementation head `4467908334d94b2bb3c9b23fb6856ac178f3ef40` reported 3 non-backend workflows successful; backend tests had 1 failure and 561 passed / 11 skipped.
- The sole failure was a test assumption that two lease timestamps must differ at one-second SQLite timestamp precision. The expired attempt and its renewed lease both landed in the same second; the attempt ID and generation assertions had passed.
- Removed the brittle timestamp-order assertion in commit `565dc7d2c3991239a0765700992ee42f29922b40`. This is a test-only correction; the implementation remains unchanged.
- CI for the corrected head is pending. The earlier backend failure is not being represented as a pass.
