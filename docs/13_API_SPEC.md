# 13 · API Specification

This is the initial contract outline. Exact paths and payloads must be finalized alongside implementation and OpenAPI generation.

## API conventions
REST/JSON under `/api/v1`; UUID identifiers; UTC ISO-8601 timestamps; structured error envelope; pagination for collections; idempotency key for generation submission; optimistic concurrency for edits.

## Project endpoints
- `GET/POST /projects`
- `GET/PATCH /projects/{project_id}`
- `GET/POST /projects/{project_id}/scenes`
- `GET/POST /scenes/{scene_id}/shots`
- `GET/PATCH /shots/{shot_id}/direction`

## Assets
- `GET/POST /projects/{project_id}/assets`
- `POST /assets/{asset_id}/versions`
- `POST /asset-versions/{version_id}/approve`
- `GET /assets/{asset_id}/versions`

## Generation
- `POST /shots/{shot_id}/keyframes`
- `POST /shots/{shot_id}/video-generations`
- `GET /generations/{generation_id}`
- `POST /generations/{generation_id}/approve`
- `POST /generations/{generation_id}/cancel`

Submission returns a persisted job/generation resource. Paid jobs may return `awaiting_approval` and must not be dispatched before consent.

## Jobs and providers
- `GET /jobs`, `GET /jobs/{job_id}`, `POST /jobs/{job_id}/retry`
- `GET /providers`, `GET /providers/{provider_id}/capabilities`
- `POST /cost-estimates`

## Editorial and export
- `GET/POST /timelines`
- `PATCH /timelines/{timeline_id}`
- `POST /exports`, `GET /exports/{export_id}`

## Errors
Include stable code, human-readable message, retryability, correlation ID and safe details. Never include credentials or raw secret-bearing provider responses.
