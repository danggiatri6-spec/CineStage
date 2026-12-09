# PC + Cloud Deployment Architecture

## Product decision

CineStage supports two first-class deployment targets from the same codebase:

1. **Desktop / PC**: the editor and CineStage API run on the creator's machine. CelStudio renders locally and native projects remain available offline.
2. **Cloud**: the editor connects to a remote CineStage API. CelStudio runs in isolated server-side worker processes and project workspaces are resolved using the authenticated tenant and project identity.

The two targets share project schemas, timeline semantics, CelStudio patches, Director plans, asset versioning, and provider capability contracts. Deployment changes where execution and persistence happen, not what a project means.

## Runtime topology

### Desktop

```text
CineStage Desktop UI
        |
 Local CineStage API
        |
 Local Workspace Provider
        |
 Pinned + patched CelStudio runtime
        |
 Local render / local media / local job worker
```

Desktop mode must remain usable without cloud credentials for native CelStudio authoring and rendering. Remote AI generation is an optional provider capability and may require connectivity.

### Cloud

```text
Browser / Desktop Client
        |
 Authenticated CineStage API
        |
 Tenant-aware Workspace Provider
        |
 Durable project + asset metadata
        |
 Execution queue / scheduler
        |
 Isolated CelStudio render workers
        |
 Object storage / media delivery
        |
 External image, video, and speech providers
```

The API must not execute long renders inline. It creates durable jobs; workers claim jobs, render or submit provider work, and publish status/results. Worker processes use the same pinned CelStudio source and patch lock as desktop.

## Workspace isolation

- API request bodies never supply filesystem paths.
- Every cloud workspace lookup receives a trusted `ExecutionPrincipal`.
- The cloud workspace layout currently defined for mounted-volume deployments is:
  `<workspace-root>/<tenant_id>/<project_id>/series.json`.
- Tenant and project IDs are validated as single path segments.
- Resolved paths must remain beneath the configured workspace root; symlink escapes are rejected.
- A cloud provider must not implement the legacy tenant-blind `resolve_series(series_id)` path.
- Project ID remains the CelStudio Series ID at the current API boundary. If this identity model changes, route and storage contracts must change together.

## Persistence and rendering

The first cloud adapter may materialize an object-store project into a tenant-scoped worker workspace, run CelStudio, then persist the changed project and generated outputs atomically. It must:
- pin the project revision and asset manifest revision at job creation;
- use a lease/fencing token to prevent stale workers from publishing;
- write outputs to temporary object keys and publish a manifest only after validation;
- preserve content hashes and immutable asset versions;
- clean temporary workspaces and abandoned outputs;
- enforce per-tenant quotas and bounded disk, memory, CPU, and render duration.

Do not mount a shared SQLite database across multiple cloud hosts. The current SQLite JobStore is suitable for a single-host desktop MVP and a single-host cloud pilot only. Horizontal cloud execution requires a shared transactional database and distributed job claiming/leases. Object storage is for blobs and project snapshots, not a replacement for transactional job state.

## Security requirements

- OIDC/JWT or a trusted identity gateway establishes the principal; client JSON cannot choose tenant or project identity.
- Every project, asset, media, and job read/write is scoped to that principal.
- Signed media URLs are short-lived and scoped to a specific immutable asset.
- Provider credentials remain server-side; never ship them in the desktop frontend.
- Cloud workers run with least-privilege credentials and isolated temporary workspaces.
- Local mode uses explicit trusted roots and must not silently fall back to cloud or vice versa.

## Implementation status

### Implemented
- CelStudio runtime protocol shared by API/editor workflows.
- Local explicit-root workspace provider for desktop.
- Principal-aware tenant-scoped mounted-workspace provider for cloud filesystem pilots.
- Series API prefers principal-aware workspace resolution when available.
- Existing durable job model, authorization receipts, lease-aware service, and separate worker loop.

### Not yet implemented; do not describe as available
- Object-store workspace materialization and atomic upload/publish.
- Shared cloud database and distributed queue/lease implementation.
- Cloud worker autoscaling, container sandboxing, and multi-region scheduling.
- Desktop installer/updater and packaged local CelStudio runtime.
- Production OIDC deployment configuration, hosted secrets, quotas, billing, and observability.
- Browser-to-cloud media streaming at production scale.

## Release gates

### Desktop MVP
- Install and launch on a clean supported PC.
- Bootstrap the pinned CelStudio revision and patch overlay.
- Create/open/save a project offline.
- Render frames and native animation locally.
- Edit audio and export a synchronized audiovisual file.
- Local job worker recovers safely after restart.

### Cloud pilot
- Two tenants can use the same project ID without seeing each other's files.
- Workspace traversal and symlink escape tests pass.
- API and worker can restart independently without losing job state.
- A worker can be killed mid-job; lease expiry/retry cannot publish stale output.
- Project and asset revisions are immutable and pinned for each job.
- Large media is transferred through object storage, not JSON API payloads.

### Cross-deployment parity
- The same project fixture loads and compiles in desktop and cloud workers.
- Timeline frame/sample clocks and render settings match.
- Native output hashes match where the renderer and environment are deterministic; otherwise visual/audio tolerances are explicitly tested.
- Switching deployment target never silently rewrites project schema or asset identity.
