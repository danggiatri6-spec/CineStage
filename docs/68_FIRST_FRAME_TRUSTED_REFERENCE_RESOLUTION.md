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
