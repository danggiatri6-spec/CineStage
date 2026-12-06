# Canonical Editorial Timeline

CineStage uses a project-level, frame-accurate timeline as the interchange contract between shot generation, review, editing, and export. The initial model is OTIO-inspired but does not require OpenTimelineIO at runtime. An adapter can later import/export OpenTimelineIO without making the editor's internal model depend on a particular NLE.

## Why a canonical timeline

The Comic-drama project demonstrates the value of keeping editorial order, durations, media references, and generation provenance in one stable JSON object. CineStage adopts that boundary and strengthens it with integer frame positions, rational frame rates, globally unique clip IDs, typed tracks, and validated transition references.

The FlixML workflow registry demonstrates a complementary pattern: generation graphs are reusable templates with declared metadata and runtime parameters. CineStage should keep those provider workflow templates outside the timeline. A timeline clip points to an immutable artifact; a generation request points to a workflow/provider configuration. Neither owns the other's lifecycle.

## Domain rules

- Timeline positions and durations are integer frames, not floating-point seconds. Frame rate is a rational numerator/denominator pair (for example 30000/1001).
- Video and audio are separate typed tracks. Image artifacts are valid picture track media; audio artifacts are valid only on audio tracks.
- A clip references an immutable asset version or a media URI. Content hashes and generation provenance are retained when known.
- Clip IDs are globally unique within a timeline. Scene and shot IDs may be reused in metadata where appropriate.
- Clips on one track are ordered and cannot overlap in the initial model. Transitions are explicit objects referencing two adjacent clips on the same track. A future overlap-based transition model can be introduced by schema versioning rather than ambiguous implicit timing.
- Generation provenance records provider, model, job, attempt, prompt hash, input asset versions, and generation time. It does not alter editorial placement.
- Timeline export is non-destructive: it references source artifacts and never overwrites generated media.

## Product implications

Keyframe-first and video-first remain equal. A keyframe can be a picture clip or a shot reference without being a mandatory prerequisite for a video clip. A video generation result becomes a new immutable media artifact and can be placed on the timeline after review. Re-generating a shot creates a new take; the editor explicitly chooses which take is used by the canonical timeline.

## Implementation

The first validated domain model is in `backend/src/cinestage/editorial/timeline.py`. It intentionally contains no FFmpeg, ComfyUI, provider, or UI code. Future increments should add OTIO serialization adapters, timeline persistence/revisions, audio/video conform, and render/export orchestration as separate modules.