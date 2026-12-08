# CelStudio pinned runtime and smoke test

## Why source checkout is required

The pinned upstream revision `ebda4deae5753768e5b42136981799b6fcdbf466` does not provide a Python package build configuration. Its installation guide prescribes a source checkout, `pip install -r requirements.txt`, and `PYTHONPATH` pointing at the checkout. CineStage therefore pins the upstream Git commit rather than declaring a nonexistent package dependency.

The machine-readable pin is `backend/cinestage-runtime/celstudio.lock.json`. The upstream MIT notice is recorded there; retain the upstream LICENSE whenever source is vendored.

## Provision

From the CineStage repository root:

```bash
python scripts/bootstrap_celstudio.py
```

The script clones or verifies the exact commit, refuses a dirty or unrelated existing checkout, checks out the pinned SHA detached, and installs upstream runtime requirements. To use a custom location:

```bash
python scripts/bootstrap_celstudio.py --checkout-dir /path/to/CartoonAI
```

For offline/reproducible CI steps where dependencies are installed separately, use `--no-install`.

Expose the checkout to CineStage's Python process:

- Linux/macOS: `export PYTHONPATH="/path/to/CartoonAI:$PYTHONPATH"`
- PowerShell: `$env:PYTHONPATH = "C:\path\to\CartoonAI;$env:PYTHONPATH"`

The backend's native adapter imports `celstudio.v2.project` and `celstudio.v2.stage` from this source tree. The adapter does not translate CelStudio's script or film schema.

## Real upstream smoke test

Set `CINESTAGE_CELSTUDIO_ROOT` to the pinned checkout root and run:

```bash
PYTHONPATH="/path/to/CartoonAI:backend/src" CINESTAGE_CELSTUDIO_ROOT="/path/to/CartoonAI" \
  python -m pytest backend/tests/test_celstudio_upstream_smoke.py -q
```

The test verifies the checked-out Git SHA, loads the complete `projects/taller-v3` fixture, validates and compiles it, then renders a real frame through the native Stage and checks the PNG signature. It copies the project to a temporary directory before compilation because CelStudio writes the derived `film.json` alongside the script.

This smoke test is intentionally distinct from mock-based adapter unit tests. CI must provision the pinned checkout and run this test in a dedicated integration job before native runtime integration can be called certified.


## Revision-safe Script editing

The native project API returns both the effective `script` and the persisted `stored_script`, plus the persisted `revision`. For a Series Episode, `script` is CelStudio's merged view (Series library + Episode-local data); `stored_script` is the actual Episode `script.json`. Clients should edit the effective script, retain fields they do not understand, and send the revision returned by the last read.

Writes through `PUT /api/v1/celstudio/projects/{project_id}` require `expected_revision`. A missing precondition is rejected by request validation; a stale revision is rejected as HTTP 409 by CelStudio's native `save(..., expect_revision=...)`. Successful saves increment the native revision and retain CelStudio's `script.previous.json` backup. CineStage does not rewrite or flatten the CelStudio schema itself.

The real upstream smoke suite additionally verifies that an unknown CineStage extension object survives a native save round-trip and that a stale write is rejected. Series/Episode-specific authoring routes are implemented and mounted by the Director Core application. The routes are principal-scoped and resolve Series roots only from trusted application configuration.


## Native Episode timeline editing

`PATCH /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/timeline` applies a bounded operation list to the effective CelStudio Script. The request requires `expected_revision` and `scripts:write` authorization. Supported operations are:

- `{"type":"set_shot_duration","shot_id":"s01","duration":2.5}` — updates the native `shots[].duration` field (0.05–3600 seconds).
- `{"type":"reorder_shots","shot_ids":["s02","s01"]}` — reorders the native `shots` array and must include every existing shot ID exactly once.

The adapter validates the complete effective Script with CelStudio `check()`, compiles it with `compile_script()`, and only then writes through native `save(..., expect_revision=...)`. The native optimistic lock is the final guard against concurrent edits. Unknown Script fields, action tracks, scene data, and other shot content are retained. A stale write returns HTTP 409; invalid operations or native validation errors return HTTP 422. Compiled Film is returned for read/preview, never used as the writable source of truth.

Action editing is implemented through `add_action`, `update_action`, and `remove_action`. The UI obtains verb and parameter definitions from the pinned `project.catalogue()` response; it does not hard-code a parallel action schema. Camera motion is authored as native `shot` actions (for example `do: "cam"`) and validated by CelStudio.



## Native Series and Episode adapter

The pinned upstream source audit confirms that Series is stored independently in `series.json`; `save_series(root, series, expect_revision=...)` increments its revision and preserves `series.previous.json`. Episode discovery and metadata are delegated to `episode_ids(root)` and `episode_info(root)`, while creation is delegated to `create_episode(root, id, title)`.

The CineStage native adapter now exposes `load_series`, `save_series`, `list_episodes`, `create_episode`, `load_episode`, and `save_episode`. Every write requires an explicit non-negative `expected_revision`. Episode IDs are checked against the native Series episode list before a path is resolved, and the resolved Episode must remain directly inside the Series `episodes` directory.

Episode reads return both CelStudio's effective merged script and its persisted `stored_script`. Episode writes go through the upstream `save(..., expect_revision=...)`, which applies CelStudio's inverse `_strip` operation so Series Library assets and inherited defaults are not flattened into the Episode file. The real-runtime smoke suite covers Series and Episode revision increments, previous-file backups, inherited defaults, unknown extension preservation, stale-write rejection, and traversal rejection. It also converts the complete pinned `taller-v3` project into a Series, inserts a native camera key through the Director timeline operation, and verifies the real CelStudio validation/compile/save path, action preservation, backup, revision increment, and stale-write rejection.

These adapter operations are exposed through authenticated Series/Episode HTTP routes. The first Director frontend now loads Episodes, renders native Stage frames, edits shot duration/order, and adds, updates, or removes native actions using revision-safe writes. Full Asset Bible authoring, real provider generation, Vision QC, and editorial export remain separate unfinished product milestones.


## Series and Episode HTTP authoring API

The Series router is exported as `series_router` from `cinestage.celstudio.http_api` and is mounted separately from the ordinary Project router. The host application must include this router and provide `app.state.celstudio_series`, a trusted mapping of authorized Series IDs to Series directories; request bodies never supply filesystem paths.

Routes:
- `GET /api/v1/celstudio/series/{series_id}` — effective Series document and revision
- `PUT /api/v1/celstudio/series/{series_id}` — save with mandatory `expected_revision`
- `GET /api/v1/celstudio/series/{series_id}/episodes` — native Episode summaries
- `POST /api/v1/celstudio/series/{series_id}/episodes` — native Episode creation
- `GET /api/v1/celstudio/series/{series_id}/episodes/{episode_id}` — effective and persisted Episode scripts
- `PUT /api/v1/celstudio/series/{series_id}/episodes/{episode_id}` — save with mandatory `expected_revision`

Every route requires an authenticated execution principal. The principal's project scope must match the Series ID; reads require `scripts:read`, writes require `scripts:write`. Episode IDs are constrained at the HTTP boundary and checked again against CelStudio's native Episode index before resolving a directory. Stale native writes return HTTP 409; missing Series/Episodes return 404; missing revision or malformed IDs return 422.

The backend repository currently provides router modules rather than a single application factory. The embedding application is responsible for mounting both `router` and `series_router`, initializing `celstudio_adapter`, and populating the trusted `celstudio_series` mapping. Integration tests mount the Series router with a fake adapter and authenticated principal; the separate pinned-runtime smoke suite exercises the real native lifecycle.


## Series Library native inspection API

Series Library remains owned by CelStudio's native `series.json` and asset files. CineStage delegates catalogue, validation and usage semantics to the pinned runtime; it does not create a parallel asset index or mutate asset files behind CelStudio.

The authenticated `series_router` exposes read-only inspection routes:

- `GET /api/v1/celstudio/series/{series_id}/library` — native `library_catalogue` with `q`, `kind` (`characters`, `sets`, `props`), `used`, `episode`, `limit` and `offset` filters.
- `GET /api/v1/celstudio/series/{series_id}/library/usage` — native `series_usage` map across Episodes.
- `GET /api/v1/celstudio/series/{series_id}/library/validate` — native `check_library` diagnostics.
- `GET /api/v1/celstudio/series/{series_id}/library/{kind}/{asset_id}/usage` — native `usage_in_series` references before an asset is retired.

All routes require the authenticated project scope to match the Series ID and `scripts:read`. The Director Core `create_app()` now mounts both the ordinary CelStudio project router and `series_router`. During host bootstrap, call `configure_celstudio_series(app, {series_id: series_root}, adapter=...)`; it validates that every trusted root contains `series.json`, rejects path-unsafe IDs, and installs the Series root mapping and shared native adapter. `configure_celstudio_projects()` remains for standalone `script.json` projects. The Series router is therefore available in the integrated Director Core app without manually editing `app.state`.

Library writes continue through the existing revision-safe Series save route (`PUT /api/v1/celstudio/series/{series_id}`), which delegates to CelStudio `save_series` and its native Library validation and backup behavior. This stage intentionally does not add direct file upload/delete endpoints: asset file lifecycle, safe replacement, and deletion protection must be designed against CelStudio's native asset conventions before exposing mutation operations.


## Episode inheritance and native timeline inspection

CelStudio's pinned `effective(series, script)` is authoritative: the Series Library is merged into the Episode's effective `characters`, `sets`, and `props` maps, with Episode-local entries winning on duplicate IDs. Series references are prepended and Episode references with duplicate IDs are suppressed. Series defaults such as fps, width, height, style, and bible are inherited only when the Episode has no local value. Native `_strip(series, script, stored)` is the inverse on save: inherited Library entries and inherited defaults are omitted from the Episode `script.json`, while Episode-local overrides remain local. CineStage must not flatten this effective view into a separate asset store.

`NativeCelStudioAdapter.compile_episode_timeline()` compiles that effective Episode script with the pinned `compile_script()` API and the Episode root. The authenticated read-only route `GET /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/timeline` returns the native schema-v2 film, ordered shots, fps, dimensions, duration, and the Episode revision. It requires `scripts:read`; the host must mount `series_router` and supply the trusted Series mapping. Timeline edits use `PATCH /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/timeline` with mandatory `expected_revision`. Supported operations are `set_shot_duration`, `reorder_shots`, `add_action`, `update_action`, and `remove_action`. Action edits operate on the ordered native `shots[].actions` list; a camera key is represented by CelStudio's native `{on: "shot", do: "cam", t, x, y, zoom, ...}` action, not a parallel camera track. Each edit is checked and compiled by the pinned runtime before the native revision-safe save. CelStudio's `check()` remains authoritative for verb names, targets, arguments, channels and easing; CineStage only checks the operation envelope and action's `on`/`do` identifiers. Unknown Script fields and unrelated actions are retained. Rendering remains delegated to the native Stage compositor rather than a CineStage timeline renderer.


The native Stage preview endpoint for an Episode is `GET /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/shots/{shot_id}/frame?t={seconds}&width={pixels}`. It resolves the Episode through the trusted Series root, then delegates to the same `render_frame()` / `Stage.frame()` compositor used by ordinary CelStudio projects. It returns PNG bytes with `Cache-Control: no-store` and requires `scripts:read`; no alternate renderer or asset path is introduced.


## Native action catalogue

The read-only route `GET /api/v1/celstudio/series/{series_id}/action-catalogue` returns the pinned upstream `project.catalogue()` result: verb groups and parameter metadata, character channels, expressions, and easing names. Director UI forms must build their choices from this response rather than hard-coded or guessed verb schemas. Action writes still pass through native `check()` and `compile_script()`, which remain authoritative for target, verb, argument, channel, expression, and easing validation.


## Director frontend vertical slice

The React/TypeScript application lives in `frontend/` and is built independently by the `Director Frontend` GitHub Actions workflow. The Vite development server proxies `/api` and `/health` to the local Director Core API.

The current UI connects to a trusted Series/Episode, reads the native Episode timeline and pinned action catalogue, and fetches preview frames through the CelStudio Stage endpoint. Shot duration, shot ordering, and native action add/update/remove operations are sent to the existing timeline PATCH route with the loaded Episode revision. A stale revision (HTTP 409) is surfaced as a reload-required conflict. Action parameter forms are generated from the native catalogue's introspected `params`; unknown fields on an edited action are retained.

The frontend is not a replacement for CelStudio Stage and does not create a parallel Film/Script format. The optional bearer token is kept in page memory only. Production use still requires the host to configure a trusted authenticator, Series roots, pinned runtime, and any required services. Provider generation, full Asset Bible editing, Vision QC, and editorial finishing are not yet part of this frontend increment.
## Asset Bible reference media and version lifecycle

Asset Bible metadata is persisted through the project-scoped repository; binary reference images use the content-addressed media store. The authenticated routes are:

- `GET /api/v1/assets/bibles/{bible_id}` — read the project Asset Bible (`assets:read`).
- `GET /api/v1/assets/bibles/{bible_id}/snapshot` — derive the canonical immutable generation projection from the authoritative Asset Bible (`assets:read`); returns the snapshot, Bible revision, and canonical SHA-256. Returns HTTP 409 until every active asset version is approved and any continuity-locked version is locked.
- `POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references?role=...&view=...` — upload JPEG/PNG/WebP reference bytes (`assets:write`, 20 MiB maximum). New references are pending review.
- `GET /api/v1/assets/bibles/{bible_id}/media/{reference_id}` — read approved media with `assets:read`; pending media is available only to principals with `assets:review`, so reviewers can inspect before approval.
- `POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/references/{reference_id}/review` — approve/revoke a reference (`assets:review`).
- `POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions` — branch a new draft from the active version (`assets:write`, mandatory `expected_revision`). The branch gets a new ID and incremented version number; appearance metadata and media references are copied, reference approvals are reset, and the new draft becomes active.
- `POST /api/v1/assets/bibles/{bible_id}/assets/{asset_id}/versions/{version_id}/status` — approve and/or lock a version (`assets:review`, mandatory `expected_revision`). A version cannot be locked before approval; revoking version approval also unlocks it.

All metadata mutations increment the Asset Bible revision exactly once and use repository optimistic concurrency; stale writes return HTTP 409. Locked versions reject reference uploads. New versions preserve the source version and rebind each copied reference to the new version, requiring explicit re-review. Generation readiness remains fail-closed: every asset's active version must be approved, and continuity-locked assets require a locked active version. This lifecycle is independent of CelStudio's native Series Library; CelStudio remains the authority for Stage assets and rendering.

## Authoritative Asset Bible verification at execution time

Director compilation remains a pure preview/compiler boundary and may accept an explicitly supplied
snapshot for offline planning. That input is **not** trusted as production authority. Both
`POST /api/v1/execution/authorizations` and `POST /api/v1/execution/jobs` now
rebuild the snapshot from the server-configured Asset Bible repository using the authenticated
tenant and project. Execution fails closed when the repository is not configured, the Bible is
not generation-ready, the Bible revision differs, or the canonical snapshot SHA-256 differs.

The selected route's asset bindings are checked against the authoritative snapshot by entity,
asset, version, type, content hash, and approved reference-image IDs. The prompt's flattened
reference-image list must exactly match those bindings. This verification runs at authorization
and again at job creation; the worker's signed-media resolver continues to re-check the Bible
revision, approval state, active version, and stored media digest when resolving reference media.

Consequently, a preview compilation is not itself proof that a generation request is trusted.
Deployments must call `configure_asset_services` with the production Asset Bible
repository before enabling generation. Keyframe-only and full-video-only routes remain independent;
hybrid plans still carry separate keyframe and video prompt packages.


## Generation provider registry and Scorpio AI integration boundary

The backend now provides a typed `ProviderRegistry`. Register each adapter together with a
server-owned `ProviderCapabilities` declaration; provider ID, model ID, and capability version
must agree. Authorization and job creation both verify the compiled prompt package against this
registry, including the route's declared support. This prevents a client-supplied capability
claim from silently widening a provider's supported modes.

Bootstrap with `configure_generation_providers(app, registry)`. Install the same registry in
the worker process that runs `ExecutionService.run_one`; do not use client-provided model
capabilities as the production registry. Keep capability declarations conservative until verified
against the provider's official documentation and account-level model access.

`ScorpioAIProvider` is reserved under provider ID `scorpio_ai`. It delegates the normalized
submit/poll/cancel contract to an injected `ScorpioAITransport`. The transport is intentionally
not implemented against a guessed URL, authentication scheme, or payload. Once Scorpio AI's
official API specification and credentials are available, implement that transport and normalize
its responses to `ProviderSubmission` and `ProviderStatus`. Until then, the adapter fails closed.

The provider contract preserves three independent generation paths: keyframe-only requires
keyframe support; video-only requires video support and no CelStudio frame input; hybrid compiles
separate keyframe and video route packages and requires both capabilities. Provider outputs remain
unapproved until reviewed and attached to an Asset Bible version through the asset lifecycle.
