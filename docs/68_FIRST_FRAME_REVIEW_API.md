# Authenticated first-frame review API

CineStage exposes a tenant-scoped, server-authoritative review lifecycle:

- `POST /api/v1/first-frames/reviews`: requires `first_frame:compose`; the project ID must match the authenticated principal. The configured asset authorizer resolves each submitted reference against the authenticated tenant/project and returns its canonical approved version, URI and SHA-256; client-supplied approval flags and hashes are not trusted. The configured composer renders the frame and the API persists the pending review before returning it.
- `GET /api/v1/first-frames/reviews/{review_id}`: requires either `first_frame:compose` or `first_frame:approve`; returns only a pending review belonging to the principal's tenant and project.
- `POST /api/v1/first-frames/reviews/{review_id}/approve`: requires `first_frame:approve`; reviewer identity and approval time come from the authenticated principal and server clock, never request JSON.

Pending reviews and immutable approval evidence are stored in the file-backed SQLite ledger. Approval is serialized in a write transaction; the pending record transitions to approved with the approval insert. A review cannot be approved twice. The returned bearer approval token is stored only as a SHA-256 digest and must be retained securely by the caller for the later LTX submission.

The API intentionally returns 503 if the composer, trusted asset authorizer or approval store has not been configured. The production app factory still requires deployment bootstrap to inject persistent stores, renderer, and providers. SQLite is a local durable adapter, not a distributed cloud database.

## Receipt-based LTX handoff

- `POST /api/v1/first-frames/reviews/{review_id}/video-authorization` requires both `first_frame:use` and `execution:create`.
- The API retrieves the approved reference from the tenant/project-scoped approval ledger; it never accepts a client-provided approval descriptor as authoritative.
- It checks that the approved frame's `shot_id` matches both the immutable Director plan and the content of the trusted, integrity-verified approved/locked Director revision, and that the selected enabled video route targets a registered LTX model.
- It injects a non-secret, DB-verifiable `approved_first_frame` binding into the video prompt package, then calls the existing `ExecutionService.issue_authorization` to issue the standard receipt.
- The response contains the exact bound `execution_plan` and authorization receipt. Submit that unchanged plan and receipt through the existing `POST /api/v1/execution/jobs` route with an idempotency key. The ordinary receipt/Director revision/Asset Bible/provider checks remain in force.
- The approval bearer token is not copied into the execution snapshot. LTX verifies the internal binding against the approval database immediately before selecting the image-to-video endpoint.

The LTX adapter prefers this server-verified composite first-frame binding over ordinary references. This keeps the reviewed composition as the actual I2V starting frame while preserving the rest of the original asset bindings for audit and continuity.