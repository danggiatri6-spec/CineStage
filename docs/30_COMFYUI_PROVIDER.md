# ComfyUI Provider Adapter

**Status:** Initial adapter and mocked contract tests added; real ComfyUI execution is not yet verified.

## Ownership and integration

ComfyUI is a Python `GenerationProvider` registered through the existing execution provider registry. Job lifecycle, idempotency, attempts, scheduling, leases, cancellation state, and durable job records remain owned by CineStage's existing Python `JobStore` and `ExecutionService`. This adapter does not add a second queue.

Implementation:
- `backend/src/cinestage/execution/comfyui_provider.py`
- `backend/tests/test_comfyui_provider.py`

## Configuration

Construct `ComfyUIProvider` with:
- `model_id`: CineStage model identifier for the installed workflow/model combination.
- `workflows`: approved `WorkflowTemplate` objects imported from ComfyUI API-format JSON.
- `client`: `UrllibComfyUIClient(base_url, headers, timeout)` or a deployment-specific client.
- `output_persister`: deployment callback that copies ComfyUI output files into CineStage durable media storage and returns a descriptor containing `asset_uri`.
- `known_node_classes`: server-side allow-list of installed/approved node classes.
- `media_input_resolver`: required when workflow inputs contain `$media_ref`; securely fetches the signed media URI and uploads it using the deployment-approved ComfyUI upload path, returning the resulting ComfyUI filename.

Do not accept a client-supplied graph at generation time. Select a server-registered workflow ID and exact version. A workflow's logical input contract is declared at import/approval time using `WorkflowPort` and a server-owned `input_bindings` map. For example, `reference_image -> 12.image` and `positive_prompt -> 27.prompt`. Every required port must have a declared node mapping. Client payloads cannot introduce new node targets.

The prompt package must include:

```json
{
  "comfyui_workflow": {
    "workflow_id": "approved-i2v-workflow",
    "version": 1,
    "bindings": {
      "reference_image": {"$media_ref": "content-addressed-reference-id"},
      "positive_prompt": "A cinematic shot description"
    },
    "node_bindings": {}
  }
}
```

Logical `bindings` are checked against declared workflow input ports and mapped to graph nodes only through the server-owned `input_bindings`. The optional `node_bindings` field is reserved for additional server-approved overrides and cannot override logical input mappings. A `{"$media_ref":"..." }` value resolves against the immutable job's `resolved_media` list and is passed to an injected `media_input_resolver` which must upload the approved image to ComfyUI and return its ComfyUI input filename. ComfyUI's standard LoadImage node expects an uploaded server-side filename; an HTTPS signed URL is not treated as a filename. Unknown nodes, unknown inputs, missing required logical ports, unregistered versions, and unresolved node classes fail closed.

## API lifecycle

- Submit: `POST /prompt`, passing the approved API graph and a deterministic client ID for tracing.
- Poll: `GET /history/{prompt_id}`; if no completed history is present, inspect `GET /queue` to distinguish running from pending.
- Completion: hand output metadata to `output_persister`. It must copy the media into durable storage and return a stable `asset_uri`; a temporary ComfyUI URL or local filename is not sufficient.
- Cancellation: deliberately unsupported in this initial adapter. ComfyUI's general interrupt endpoint is not a verified job-scoped cancellation API, so the adapter refuses rather than interrupting a different active task.

## Important reliability limits

ComfyUI's standard `/prompt` API does not provide a general idempotency-key guarantee. The deterministic client ID is a trace identifier, not a promise of deduplication. A process crash after upstream acceptance but before CineStage stores the returned prompt ID can cause duplicate upstream work on retry. Production rollout must either:
1. accept and expose this at-least-once submit limitation, or
2. deploy a ComfyUI gateway with durable idempotency keyed by CineStage job/attempt, or
3. implement a durable submission-intent/reconciliation protocol with a verified way to discover accepted prompts.

The current adapter uses synchronous HTTP calls to match the existing `GenerationProvider` contract. Network timeouts must be configured below the Worker lease/heartbeat budget. A future async provider contract can be considered only if the current worker architecture requires it.

## Security and deployment

- Keep ComfyUI on a private network; do not expose its API directly to untrusted clients.
- Inject authentication headers through deployment configuration; never store secrets in workflow JSON or prompt packages.
- Restrict base URL and outbound network access to approved ComfyUI hosts to prevent SSRF.
- Imported workflows are inert JSON. This adapter does not install custom nodes, download model files, or execute arbitrary workflow code.
- Custom nodes are executable software and must be installed and allow-listed separately.
- Validate approved reference access and tenant/project ownership before generating provider-accessible URLs.
- Pin workflow version, model checkpoint, custom-node versions, and relevant runtime configuration in job provenance.

## Tests and acceptance

Mock tests cover workflow selection, version checks, explicit bindings, unknown node rejection, submit response parsing, pending/running/completed polling, durable output descriptor enforcement, and fail-closed cancellation.

Before claiming a real video-generation path works, add an integration test against a pinned ComfyUI deployment and approved I2V workflow. Verify:
- exact node classes and model files are installed;
- the reference image is accessible to ComfyUI;
- the workflow accepts the mapped prompt/seed/dimensions/duration controls;
- the generated video is copied into durable storage and registered as a CineStage asset;
- restart/retry behavior is documented and measured;
- execution status and media URI are visible through the existing CineStage API/UI.

Mock tests do not prove Wan 2.2 or LTX-2.5 workflow compatibility or successful media generation.


## Application registration

Use `configure_comfyui_provider(app, provider, capabilities)` from `cinestage.director.api`. This registers the provider/model pair in the same `ProviderRegistry` used by Director capability declarations and the existing `ExecutionService`. Do not instantiate a separate ComfyUI queue or bypass capability negotiation. The capability declaration must match the provider/model identity and explicitly describe supported modes, duration, frame rates, aspect ratios, reference count, and supported controls.
