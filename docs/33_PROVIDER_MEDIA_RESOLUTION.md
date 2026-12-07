# Provider Media Resolution Boundary

## Why this boundary exists

Asset Bible reference IDs are SHA-256 content identifiers, not public URLs. The compiler must preserve these logical IDs in its immutable prompt package. A remote generation provider cannot fetch a local filesystem path or a private application endpoint that it cannot authenticate against.

## Contract introduced

`cinestage.execution.media_resolver` defines:

- `ProviderMediaReference`: reference ID, provider-accessible URI, MIME type, SHA-256, and expiry timestamp.
- `ProviderMediaResolver.resolve(...)`: a deployment adapter receives the authenticated tenant/project scope and the immutable asset snapshot ID/version, then resolves one reference.

## Required implementation behavior

A production resolver must:

1. Load the exact Asset Bible revision pinned by the execution snapshot.
2. Verify tenant and project ownership.
3. Verify that the reference belongs to a version included in the approved snapshot and remains approved.
4. Verify the stored bytes against the SHA-256 digest.
5. Create a short-lived provider-accessible HTTPS URL or upload the bytes through the provider's documented media-upload API.
6. Return an expiry timestamp and never expose local filesystem paths or permanent public URLs.
7. Reject missing, revoked, stale, cross-project, or hash-mismatched references.

## Current status

This commit defines the strict adapter contract only. The current execution worker still submits the provider-neutral prompt package as-is; it does not yet resolve media IDs into remote URLs or upload references. Therefore, reference images can now be stored, reviewed, and previewed inside CineStage, but the actual transfer of those images into an AI model request remains an unfinished integration step.

The next implementation must bind this resolver to the approved Asset Bible repository and the selected provider's official media-ingress contract. The Scorpio AI adapter remains fail-closed until its official API contract is available.
