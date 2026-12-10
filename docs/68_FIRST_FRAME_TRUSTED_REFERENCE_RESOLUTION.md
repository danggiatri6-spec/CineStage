# First-frame review API: trusted reference resolution

The browser is allowed to select reference images, but it is not an authority for asset identity or media metadata.

## Create request contract

`POST /api/v1/first-frames/reviews` accepts only opaque `reference_id` values in each reference selection. The request model rejects extra fields. In particular, the browser cannot submit or override:

- asset ID or version ID;
- reference role;
- media URI;
- SHA-256 digest;
- approval state.

The authenticated principal supplies the tenant and project boundary. The server-side `first_frame_reference_authorizer` receives the principal and the opaque reference selection. It must resolve the reference from the tenant/project-owned Asset Bible and return a complete `FrameReference` containing the canonical asset/version binding, role, HTTPS media URI, digest, and current approval state.

The API verifies that the resolved reference ID matches the requested ID and that the authoritative record is approved. The canonical references—not browser-provided media metadata—are passed to the composer and persisted into the review provenance.

## Authorizer requirements

An implementation must:

1. Scope lookup by both `principal.tenant_id` and `principal.project_id`; never perform a global reference-ID lookup.
2. Require the reference to belong to the requested Asset Bible/project.
3. Resolve the active, approved asset version and the reference's actual role.
4. Resolve a server-controlled media URI and digest from the trusted asset/media store.
5. Fail closed for missing, revoked, stale, cross-tenant, or cross-project references.

The authorizer is a deployment-injected trust boundary. A callback that copies request data or trusts browser-supplied metadata is not a valid production implementation.

## Compatibility

This is an intentional request-contract tightening. Existing clients must send:

```json
{
  "references": [
    { "reference_id": "character-ref-id" },
    { "reference_id": "scene-ref-id" }
  ]
}
```

The internal composer continues to consume complete `FrameReference` records. Only the public HTTP request uses the ID-only selection model.
