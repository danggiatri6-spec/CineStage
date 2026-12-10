# Continuity Review Gate

## Purpose

The remote VLM contact-sheet reviewer is an evidence detector, not an editor
and not an approval authority. This gate converts its validated findings into
a deterministic workflow disposition.

## Dispositions

- `no_detected_issues`: no finding was returned for the supplied evidence.
  The take still requires creator approval.
- `review_required`: one or more informational/warning findings, or critical
  findings below the blocking confidence threshold, require creator review.
- `generation_blocked`: at least one critical finding meets the configured
  confidence threshold (default 0.85). The take must not progress until corrected
  or explicitly overridden through an authorized creator workflow.

The gate never approves, modifies, or deletes a take. A retry is recommended
only for high-confidence critical findings. Threshold configuration is explicit
and validated.

## Scope and provenance

Every finding's shot IDs must belong to the server-provided contact-sheet
context. Unknown IDs are rejected rather than attached to arbitrary shots.
The media URI remains HTTPS and host-allow-listed. The VLM sees only server-built
context from the immutable job, approved Asset Bible snapshot and shot manifests.

## Important limitation

A VLM's confidence is not a calibrated probability or a guarantee of visual
identity. Empty findings mean only that no issue was detected in the supplied
image/context. They do not prove that the full-resolution video, audio,
performance or every frame is correct. Creator approval remains mandatory.
