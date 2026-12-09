# PC Desktop and Cloud Deployment Workstream

## Goal

Deliver one CineStage product with two supported deployment targets: a desktop/local installation and a cloud-hosted service. Both targets must use the same project format, runtime contracts, editorial timeline, asset identity model, and CelStudio engine integration.

## Scope

### Desktop application
- Package a desktop shell and launcher without forking core application logic.
- Detect and manage the local CineStudio/CelStudio runtime.
- Keep project files and media local by default; support offline native animation workflows.
- Provide explicit runtime health, version, capability, and diagnostic reporting.
- Make local paths configurable and enforce workspace boundaries.

### Cloud deployment
- Define deployable API, worker, database, and object-storage boundaries.
- Keep API processes stateless; execute rendering and long-running generation in workers.
- Store media and project snapshots behind a storage interface, not in API-local paths.
- Use tenant/project-scoped authorization for every read and write.
- Support resumable uploads, signed media access, job status, cancellation, retry, and bounded resource use.

### Shared runtime contract
- Introduce a deployment-neutral runtime descriptor and capability handshake.
- Keep Local Runtime and Remote Runtime adapters behind the same application-facing interface.
- Do not let UI code assume filesystem access or a local process.
- Make unsupported capabilities explicit; fail closed rather than silently falling back to unsafe local paths.
- Keep CelStudio as the native animation engine; do not replace it with a new 3D engine.

## Architecture boundaries

`Desktop UI / Web UI -> CineStage API contract -> Runtime Adapter -> CelStudio Engine`

Cloud execution:

`Web UI -> API -> durable job queue -> render/generation worker -> object storage`

Desktop execution:

`Desktop UI -> local API/runtime adapter -> local CelStudio process -> local project/media store`

## Delivery sequence

1. Audit the current application entry points, packaging, API auth, workspace providers, job model, and CelStudio adapter before changing code.
2. Define typed runtime and storage contracts with compatibility tests.
3. Implement local runtime discovery/health and desktop launcher integration.
4. Implement cloud worker bootstrap and durable job execution against the same contracts.
5. Add project/media sync with revision checks and conflict-safe behavior.
6. Add packaging, deployment manifests, smoke tests, and operational documentation.

## Acceptance criteria

- A project created locally can be opened in cloud mode without changing its semantic project data.
- A cloud project can be synchronized to a desktop workspace with revision checks.
- The same runtime capability contract is consumed by desktop and web clients.
- Rendering is executed by an explicitly selected local or cloud worker.
- Cloud API processes do not depend on API-local persistent files.
- Tenant isolation and path traversal tests cover project, media, and job operations.
- No claim of cloud readiness until deployment, storage, queue, and end-to-end tests pass.

## Non-goals

- No full 3D rewrite.
- No hard dependency on Blender, Unreal, or Godot.
- No provider-specific AI video API assumptions in the desktop/cloud shell.
- No hidden automatic upload of local project media; synchronization must be explicit and visible.


## First implementation increment: runtime descriptor contract

The initial code increment adds `cinestage.runtime_contracts` with immutable
`RuntimeDescriptor`, `RuntimeCapability`, and `RuntimeHealth` records plus a
`RuntimeAdapter` protocol. Both desktop-local and cloud-remote deployments use
the same descriptor shape. Capabilities must be explicitly declared; an absent
capability is unavailable, and an unavailable capability must include a reason.

This is a contract only. It does not yet discover or launch a local CelStudio
process, connect to a remote API, synchronize projects, or provide authentication.
The engine identity remains pinned to CelStudio; no 3D engine substitution is allowed.


## Runtime contract validation increment

Runtime descriptors now reject unknown deployment kinds, non-tuple capability collections, and invalid health timestamps. This strengthens the shared contract; concrete local process discovery and remote health adapters remain separate implementation tasks.
