# CelStudio Intelligence Snapshot

GET /api/v1/celstudio/series/{series_id}/intelligence

The endpoint returns a versioned, machine-readable snapshot for AI agents and other editor clients. It is grounded in the configured native adapter's callable methods and, when available, CelStudio's own native catalogue() result.

It distinguishes adapter-exposed operations from the native action catalogue and states project-dependent limitations.

## Safety contract

- AI clients may only request operations exposed by the adapter.
- Unknown operations must be rejected.
- Timeline writes remain revision-guarded and pass CelStudio native validation and compilation before persistence.
- The AI layer must not bypass the adapter or write script.json directly.
- Missing native catalogue evidence is reported as unavailable; verbs are never guessed or synthesized.

This is the first runtime-knowledge slice, not yet a full source index, call graph, skill library, or visual-QC system.
