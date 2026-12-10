# Authenticated first-frame review API

CineStage exposes a tenant-scoped, server-authoritative review lifecycle:

- `POST /api/v1/first-frames/reviews`: requires `first_frame:compose`; the project ID must match the authenticated principal. The configured asset authorizer resolves each submitted reference against the authenticated tenant/project and returns its canonical approved version, URI and SHA-256; client-supplied approval flags and hashes are not trusted. The configured composer renders the frame and the API persists the pending review before returning it.
- `GET /api/v1/first-frames/reviews/{review_id}`: requires either `first_frame:compose` or `first_frame:approve`; returns only a pending review belonging to the principal's tenant and project.
- `POST /api/v1/first-frames/reviews/{review_id}/approve`: requires `first_frame:approve`; reviewer identity and approval time come from the authenticated principal and server clock, never request JSON.

Pending reviews and immutable approval evidence are stored in the file-backed SQLite ledger. Approval is serialized in a write transaction; the pending record transitions to approved with the approval insert. A review cannot be approved twice. The returned bearer approval token is stored only as a SHA-256 digest and must be retained securely by the caller for the later LTX submission.

The API intentionally returns 503 if the composer, trusted asset authorizer or approval store has not been configured. The production app factory still requires deployment bootstrap to inject persistent stores, renderer, and providers. SQLite is a local durable adapter, not a distributed cloud database.
