# Provider-side Asset Bible media resolution

Asset Bible and compiler snapshots retain logical content-addressed reference IDs. They never store provider URLs or local filesystem paths.

At authorization time, execution rejects a prompt package containing reference images unless a `ProviderMediaResolver` is configured. The immutable job snapshot records the trusted tenant/project scope. At provider submission time, the worker resolves each unique reference against the exact tenant, project, AssetSnapshot ID, and snapshot version.

The resolver implementation is responsible for re-checking that the reference is still present, approved, belongs to the requested project and snapshot, and that the returned bytes match the stored content digest. It must return a short-lived HTTPS URL or an equivalent vendor upload reference (the current contract represents HTTPS URLs).

The execution boundary independently checks:
- exact reference ID echo;
- HTTPS scheme, host, and absence of embedded credentials;
- JPEG, PNG, or WebP MIME type;
- SHA-256 digest syntax;
- timezone-aware, unexpired URL expiry.

Resolved descriptors are added to a transient copy of the prompt package passed to the provider. They are not written back into the immutable job snapshot, authorization hash, or Asset Bible. This keeps signed URLs out of durable job records and makes retries resolve fresh media references.

The resolver interface does not itself provide a production URL signer, storage gateway, or vendor upload adapter. Deployments must inject a resolver backed by their approved media store. A resolver must fail closed on revoked approval, missing media, cross-tenant/project access, content hash mismatch, or snapshot mismatch. Provider-specific upload adapters remain separate work; Scorpio AI remains disabled until its official API contract is verified.
