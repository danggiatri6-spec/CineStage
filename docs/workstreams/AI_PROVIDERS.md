# Workstream C — Independent Keyframe and Video Provider Routes

Base: work/celstudio-runtime-rebased

## Objective
Make keyframe-image generation and direct video generation independent, provider-neutral production routes. Hybrid is optional; neither route may require the other.

## Scope
1. Audit existing execution provider registry, route contracts, prompt packages, asset snapshot pins and media resolver.
2. Define explicit image-generation and video-generation capability contracts, including submit/poll/cancel, idempotency, timeout and normalized artifacts.
3. Keep credentials server-side and tests free of paid API calls.
4. Add deterministic mock contract tests for keyframe-only, video-only and hybrid jobs.
5. Keep Scorpio AI fail-closed until an official API contract and credentials are supplied; do not guess endpoint/auth/payload.
6. Record model/provider/input provenance and asset snapshot versions on every output.

## File ownership
Own backend/src/cinestage/execution/**, backend/tests/test_execution_*.py, and provider documentation. Avoid Director and Editorial code; coordinate only through existing job/PromptPackage/artifact contracts.

## Acceptance
- Keyframe-only route succeeds without a video provider.
- Video-only route succeeds without Stage or keyframe artifacts.
- Hybrid route shares one immutable asset snapshot.
- Provider lifecycle is idempotent and cancel/retry safe.
- Tests use fakes only; no live paid API requests.
- Real vendor adapters are added only against verified official API documentation.

## Explicit non-goals
No replacement for CelStudio rendering and no assumptions about Scorpio API details.
