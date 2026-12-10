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
A production renderer must persist the image and approval record durably before LTX
can consume it. The next integration step will adapt `ApprovedFirstFrame.as_ltx_reference()`
to the execution media resolver and make LTX reject non-approved composite descriptors.

## Safety and continuity
- Never select the first of several references and discard the rest.
- Never use unapproved or unversioned asset images.
- Preserve source identity and role metadata even though the video provider receives
  one composite image.
- Treat generated composite pixels as a proposal: require visual review for identity,
  wardrobe, props, blocking and environment before video generation.
