# First-frame review API: trusted reference resolution

The browser is allowed to select reference images, but it is not an authority for asset identity or media metadata.

## Create request contract

`POST /api/v1/first-frames/reviews` accepts only opaque `reference_id` values in each reference selection. The request model rejects extra fields. In particular, the browser cannot submit or override:

- asset ID or version ID;
- reference role;
- media URI;
- SHA-256 digest;
- approval state.

The request includes the selected Asset Bible ID, while the authenticated principal supplies the tenant and project boundary. The server-side `first_frame_reference_authorizer` receives the principal, Bible ID and opaque reference selection. When `configure_asset_services` is configured with the signed provider-media gateway, CineStage installs a default resolver that loads the Bible in the authenticated tenant/project, checks the active version and approval state, and issues a short-lived signed HTTPS media URL. Deployments may replace this resolver with a cloud-native implementation.

The API verifies that the resolved reference ID matches the requested ID and that the authoritative record is approved. The canonical references—not browser-provided media metadata—are passed to the composer and persisted into the review provenance.

## Authorizer requirements

An implementation must:

1. Scope lookup by both `principal.tenant_id` and `principal.project_id`; never perform a global reference-ID lookup.
2. Require the reference to belong to the requested Asset Bible/project.
3. Resolve the active, approved asset version and the reference's actual role.
4. Resolve a server-controlled media URI and digest from the trusted asset/media store.
5. Fail closed for missing, revoked, stale, cross-tenant, or cross-project references.

The authorizer is a server-side trust boundary. A custom callback that copies request data or trusts browser-supplied metadata is not a valid production implementation. The default resolver requires `provider_media_public_base_url` and `provider_media_signing_secret` to be configured together; without a reachable signed media gateway, first-frame composition must fail closed.

## Compatibility

This is an intentional request-contract tightening. Existing clients must send:

```json
{
  "bible_id": "asset-bible-id",
  "references": [
    { "reference_id": "character-ref-id" },
    { "reference_id": "scene-ref-id" }
  ]
}
```

The internal composer continues to consume complete `FrameReference` records. Only the public HTTP request uses the ID-only selection model.


## Director revision picker and tenant isolation

Director revisions now persist `tenant_id` and `project_id` as indexed columns. The store migrates older SQLite databases by adding these columns and backfilling `project_id` from the immutable revision content. Legacy records retain a NULL tenant binding and are intentionally excluded from tenant-facing lists and approval transitions until an administrator performs an explicit ownership migration.

New revisions created through `POST /api/v1/director/revisions` are bound to the authenticated tenant and project. Approval through `POST /api/v1/director/revisions/{revision_id}/approve` requires `director:approve` and applies the same tenant/project predicate in the database update. The first-frame UI can list only approved/locked revisions for its exact tenant, project and shot via `GET /api/v1/director/revisions?shot_id=...`.

The list endpoint returns metadata only. The existing execution-plan JSON remains a separate required input until the Director plan compiler is wired to the selected revision plus the project's approved asset snapshot and provider capability registry.


## Automatic Director execution-plan compilation

The review workspace no longer needs the creator to paste a Director execution-plan JSON when the required services are configured:

1. `GET /api/v1/director/revisions?shot_id=...` lists approved/locked revisions scoped to the authenticated tenant, project and shot.
2. `GET /api/v1/director/provider-capabilities` exposes only the server-registered capability catalogue.
3. `POST /api/v1/director/revisions/{revision_id}/execution-plan` loads the tenant-scoped approved revision and project Asset Bible, freezes the approved Asset Bible into an `AssetSnapshot`, selects the exact registered provider/model capability declaration, and compiles the Director plan.
4. The UI displays the compiled JSON for inspection; the creator can review it before asking the server to issue the first-frame-bound execution receipt.

Compilation reads approval state from the revision ledger. The authored revision payload and its content hash remain immutable even though the authored JSON may still contain its original `draft` status. The compiler accepts the separately verified ledger status for this purpose.

This route fails closed if the revision is not approved/locked, the revision integrity check fails, the Asset Bible is not generation-ready, the requested provider/model is not registered, or asset bindings/capabilities block compilation. It does not submit a provider job.
