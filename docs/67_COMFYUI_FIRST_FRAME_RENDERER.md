# ComfyUI first-frame renderer

ComfyUIFirstFrameRenderer adapts a registered API-format ComfyUI image workflow to the first-frame composer contract.

## Trust boundary

- Workflow graph, version and node allow-list are server-owned; clients cannot submit arbitrary graphs.
- The workflow must be text-to-image or image-to-image and declare composition, locked-fact and forbidden-change inputs.
- Each approved source reference is resolved through an injected asset resolver. The resolver must verify the pinned asset version and SHA-256 before uploading it to ComfyUI.
- The executor must submit the graph, wait for ComfyUI terminal success, fetch the actual output, persist it durably, compute its SHA-256 and return source provenance. Its idempotency key is derived from the shot, ordered reference identities/versions/hashes, composition direction, locks, prohibitions, canvas size and workflow source hash, so an exact retry is stable but a revised shot cannot accidentally reuse a stale composite.
- The adapter validates the output descriptor through CompositeArtifact; the composer independently checks source IDs and hashes against the original request.
- Only after human approval can the composite reference enter the LTX path.

## Explicit deployment work still required

The adapter deliberately does not invent ComfyUI node names or assume a particular custom compositor. A deployment must register a reviewed image workflow and provide:
1. an asset resolver backed by the content-addressed media store;
2. an executor that handles prompt submission, queue/history polling, output download and durable persistence;
3. a workflow with the logical ports declared by the template.

The existing generic ComfyUI video provider is not silently reused as an image renderer: its current route contract is video-only. No real image has been generated until those deployment dependencies are configured and exercised against a live ComfyUI instance.


## Current adapter guarantees and non-guarantees

- Constraint lists are passed as actual newline-delimited text, not escaped backslash sequences.
- Empty or missing ComfyUI image handles fail before graph submission.
- A changed composition or reference set produces a different idempotency key.
- Output source IDs and hashes are checked again by the provider-neutral composer before a review is created.
- This is still an injected execution boundary. The repository does not yet ship a live ComfyUI queue/history client, authenticated upload implementation, object-store writer, or a concrete approved image-composition graph. A green unit test only validates the adapter contract with a test executor.
