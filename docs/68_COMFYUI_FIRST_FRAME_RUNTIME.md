# Concrete ComfyUI first-frame runtime

This layer provides concrete ComfyUI HTTP operations for a review-gated image composition job.

## Implemented

- `UrllibComfyUIClient.upload_image()` sends bounded PNG/JPEG/WebP bytes to ComfyUI's multipart `/upload/image` endpoint and validates the returned filename/subfolder.
- `UrllibComfyUIClient.download_image()` fetches a ComfyUI output through `/view`, with filename/type validation and a 64 MiB response cap.
- `ComfyUIFirstFrameRuntime.resolve_reference()` loads a pinned asset through an injected server-side loader, recomputes SHA-256, identifies the image format, then uploads it to ComfyUI.
- `execute_and_persist()` submits the server-owned graph to `/prompt`, polls `/history/{prompt_id}` until success or timeout, requires exactly one output image, downloads it, validates PNG dimensions, computes SHA-256, and passes bytes plus provenance to the durable persistence adapter.
- The renderer passes ordered source reference IDs and hashes into the execution runtime. The result is still pending human review.

## Deployment boundaries

The asset loader must enforce tenant/project/asset-version authorization and return bytes matching the pinned SHA-256. The output persister must write to a durable content-addressed store and return an HTTPS URI plus the exact content hash. The workflow graph and custom nodes must be installed and reviewed on the target ComfyUI instance.

This is a concrete HTTP/runtime implementation with mocked contract tests, not proof of a live ComfyUI deployment. No live model generation, production object-store integration, approval UI, or cloud worker is claimed. The synchronous polling runtime should run in a worker thread/process, not on an async API event loop.
