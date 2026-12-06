# 18 · Development Rules

## Repository workflow
- Work on focused feature branches; keep main releasable.
- Small, reviewable commits with descriptive messages.
- Every feature includes tests, docs and migration notes where applicable.
- Never force-push shared branches or rewrite user work without explicit approval.
- Open a PR for integration; do not silently merge.

## Product rules
- Keyframe and complete-video generation are peer capabilities.
- Video-first must work without keyframes or animation.
- Animation Stage is optional and primarily communicates blocking/motion intent.
- Blender/3D is optional previs, never a mandatory final renderer.
- AI generates nuanced facial performance, gaze and natural hand detail.
- Stable asset IDs and immutable versions are mandatory.
- Director decisions and approvals must remain inspectable.

## Engineering rules
- Typed schemas at module boundaries.
- Provider-specific behavior stays inside adapters.
- Persist job intent before remote submission.
- Idempotency and reconciliation are mandatory for paid operations.
- No silent fallback that changes creative intent or incurs cost.
- Structured logs, secret redaction and actionable errors.
- No destructive overwrite of generated media or approved assets.

## Security and privacy
- Never commit API keys, tokens, passwords, personal data or private media.
- Use environment/OS secret stores and example placeholders only.
- Minimize telemetry; make collection opt-in and documented.
- Validate uploaded files and local paths; protect against path traversal and unsafe media parsing.
- Respect likeness, voice, copyright, consent and provider terms.

## Definition of done
A change is complete only when implementation, tests, type/lint checks, docs, error paths, persistence/restart behavior and UI states are addressed. Report actual test results; never claim tests ran when they did not.

## Decision records
Material architectural choices require an ADR with context, options, decision, consequences and date. Revisit decisions when evidence changes.
