# Signed provider media gateway

CineStage now includes a concrete local-storage-backed implementation of the provider media resolver contract.

## Configuration

During API bootstrap, call `configure_asset_services` with:
- the trusted `AssetBibleRepository`;
- the same `AssetMediaStore` that stores uploaded reference bytes;
- `provider_media_public_base_url`, an externally reachable HTTPS origin (no query or fragment);
- `provider_media_signing_secret`, at least 32 random bytes from a secret manager;
- an optional TTL from 30 to 900 seconds (default 300).

The resolver creates URLs at `/api/v1/assets/provider-media/{token}`. The URL is a bearer credential: do not log it, place it in analytics, or expose it in client-facing responses. TLS termination and network reachability from the AI provider are deployment responsibilities.

The execution worker must be configured with the same `SignedAssetMediaResolver` (or an equivalent resolver backed by the same repository, store, public origin and secret). Pass it to `ExecutionService(..., media_resolver=...)`. The API helper also wires it into an execution service already installed on `app.state`. Separate worker processes must construct their own resolver.

## Security behavior

- URLs are HMAC-SHA256 signed with a secret of at least 256 bits.
- The resolver checks exact AssetSnapshot ID/version and recomputes its canonical SHA-256 from the authoritative Asset Bible; it also verifies project scope, active asset version, reference membership, approval, and content-addressed image SHA-256 before issuing a URL.
- The gateway checks signature and expiry, reloads the current Asset Bible, re-checks approval and exact revision, reads the stored bytes, and verifies the digest and MIME signature again.
- Revoking approval or changing the Asset Bible revision invalidates previously issued URLs immediately.
- Responses are private/no-store and include `X-Content-Type-Options: nosniff`.
- Tokens have a short TTL and contain no filesystem paths.

## Deployment boundaries

This implementation is a single-node/local-store gateway, not a horizontally scalable object-storage signer. The local JSON repository uses a process-local lock; the local media store is single-node. Multi-worker production deployments need transactional database/object-storage adapters with the same repository and resolver contracts. Ensure the public origin is reachable by the selected provider; some providers require a vendor upload API instead of URL fetching.

No provider-specific media ingestion adapter is implied by this gateway. The provider receives resolved media descriptors, but each provider adapter must explicitly map them to its documented reference-image input schema. Scorpio AI remains fail-closed until its official API contract is verified.
