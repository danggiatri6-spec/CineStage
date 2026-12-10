# SaaS Hardening Audit Fixes

## Implemented in this branch

- Director compilation now requires a trusted ExecutionPrincipal. The production
  app factory requires OIDC issuer, audience and HTTPS JWKS configuration and
  uses an explicit CORS origin allow-list.
- Local generated-video storage supports size queries and bounded range reads.
  The HTTP endpoint emits 206/416 responses and streams 1 MiB chunks when the
  storage adapter implements the range contract. Legacy adapters retain a
  compatibility path and must be upgraded before production cloud use.
- ComfyUI and LTX JSON transports cap successful response reads at 2 MiB and
  cap captured HTTP error details.

## Remaining release blockers

- JobStore now rebuilds legacy SQLite jobs tables to remove the global UNIQUE
  constraint, adds tenant/project/idempotency uniqueness, retains global
  idempotency only for legacy unscoped local jobs, and checks foreign keys after
  migration. A tenant-isolation regression test covers duplicate keys across tenants.
- Cloud object storage must implement video_size/read_video_range or issue
  short-lived authenticated object-store redirects. A legacy read_video-only
  adapter still materializes the full object.
- The production factory installs OIDC and CORS, but infrastructure stores,
  provider credentials, durable job database and media resolver are deliberately
  deployment-injected; this is not a complete cloud deployment manifest.
- The LTX multiple-reference first-frame compositor remains a separate pipeline
  requirement and is not implemented by this patch.
