# Desktop MVP to Cloud Runtime Boundary

## Decision

CineStage ships a desktop-first MVP but uses cloud-first boundaries. The editor and
HTTP handlers address projects by authenticated logical IDs, never by client paths.
CelStudio remains the authoritative animation/compiler/renderer implementation.

## Implemented in this slice

- `SeriesWorkspaceProvider` maps an authenticated Series ID to a trusted workspace.
- `LocalSeriesWorkspaceProvider` is the desktop MVP implementation.
- `CelStudioEngineRuntime` defines the engine operations consumed by production workflows.
- `require_engine_runtime` validates a runtime at configuration time.
- The Series API resolves workspace roots through the provider rather than reading a
  raw path mapping in each request handler.

## Cloud implementation contract

A cloud deployment will provide a tenant-scoped workspace provider and a worker
runtime. The provider may expose a POSIX workspace backed by a mounted persistent
volume or a staged object-store workspace. The worker runs the pinned CelStudio
runtime against that workspace. The deployment must enforce tenant isolation,
revision/lease checks, bounded workspace lifetime, atomic persistence, and cleanup.

This commit does not claim that object storage, remote worker RPC, cloud rendering,
or multi-tenant scheduling is implemented. Those are subsequent deployment adapters.

## Invariants

1. Request bodies never contain trusted filesystem paths.
2. Workspace IDs are checked against the authenticated project scope.
3. CelStudio's own project schema, compiler, and renderer remain authoritative.
4. Desktop and cloud implementations satisfy the same engine/runtime contracts.
5. Unsupported remote capabilities fail explicitly; no local-path fallback is allowed.
