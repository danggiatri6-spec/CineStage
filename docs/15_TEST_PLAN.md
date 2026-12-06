# 15 · Test Plan

## Test layers
- Domain unit tests: versioning, direction validation, job transitions, budget and consent.
- API tests: validation, auth boundaries, idempotency, pagination and error contracts.
- Adapter contract tests: mocked provider responses, capability negotiation and error mapping.
- Worker tests: restart recovery, lease expiry, retry and cancellation.
- UI tests: shot editing, asset pinning, approvals, cost confirmation and take review.
- Media integration tests: FFmpeg probe, transcode, timeline assembly and export validation.
- End-to-end tests: keyframe-first, video-first and hybrid workflows.

## Critical acceptance cases
1. Generate and approve keyframes without creating a video job.
2. Generate a complete video without keyframes or animation stage.
3. Use optional stage guide without requiring a 3D final render.
4. Two characters face and attend to the correct partner; hand targets and prop contact remain distinct from body facing.
5. Approved asset version remains unchanged when a newer version is created.
6. Paid job is not submitted before explicit approval.
7. Duplicate submission with same idempotency key does not double-charge.
8. Worker restart recovers job state without losing artifacts.
9. Internal character/debug colors do not appear in clean output references.
10. Export records exact timeline revision and source takes.

## Test isolation
Default tests use fakes/mocks and local fixtures. Network and paid provider tests are opt-in, clearly marked and require explicit authorization. No API keys in fixtures or CI logs.

## Quality gates
Formatting, lint, type checks, unit tests, API tests and security scans must pass before merge. Record known flaky tests and do not hide failures by weakening assertions.
