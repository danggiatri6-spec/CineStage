# Multi-reference first-frame composition

## Goal
Turn the approved character, wardrobe, environment and prop references for one shot
into one controlled first-frame image. The video provider receives only this reviewed
composite as its single image-to-video input; original source references remain pinned
in provenance for audit and continuity review.

## Contract
- Every source reference must be creator-approved, HTTPS-addressable and SHA-256 pinned.
- The request identifies project, episode, shot, source asset/version, semantic role,
  composition instruction, locked facts, forbidden changes and output canvas.
- A configured `FirstFrameRenderer` owns actual image composition/generation. The
  core does not invent a vendor endpoint or pretend that a collage is a coherent frame.
- Renderer output must declare renderer/workflow versions and exact ordered source
  reference IDs and hashes. Missing, substituted or stale references are rejected.
- Output dimensions and MIME type are validated.
- The result enters `pending_review`; no code path silently approves it.
- A named creator approval produces a content-addressed one-reference descriptor for
  the video provider. The descriptor retains all original source IDs and hashes.

## Current implementation boundary
This PR adds domain contracts, validation, orchestration and tests only. It does not
ship an image model, compositor, persistence database, approval UI or provider wiring.
A production renderer must persist the image before review. `FirstFrameApprovalStore`
now persists a one-time, immutable approval record keyed by review ID and binds it to
the project, episode, shot, artifact hash, composite reference ID, reviewer, timestamp,
and original source IDs/hashes. It returns an opaque bearer token; only its SHA-256
is stored. `verify_descriptor()` checks the token and every binding against the ledger.

`LtxVideoProvider` now fails closed for `composite_first_frame` media unless an
`first_frame_approval_verifier` callback confirms the descriptor against this trusted
server-side ledger. The caller-provided `approved: true` field is not sufficient.
The API bootstrap now exposes `configure_first_frame_approval_store(app, store)`;
`configure_ltx_provider()` injects that store's verifier when the store is configured
first. Without the store, composite inputs fail closed. Deployment must provide a
file-backed SQLite path for local use or replace this adapter with a tenant-aware
cloud database implementation. No approval UI or image compositor is claimed.

## Safety and continuity
- Never select the first of several references and discard the rest.
- Never use unapproved or unversioned asset images.
- Preserve source identity and role metadata even though the video provider receives
  one composite image.
- Treat generated composite pixels as a proposal: require visual review for identity,
  wardrobe, props, blocking and environment before video generation.
