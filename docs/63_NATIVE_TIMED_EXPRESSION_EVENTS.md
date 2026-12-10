# Time-Coded Facial Expression Events

This extension compiles explicit DirectorPlan `performances[].expression_events[]`
into CelStudio's existing native `face` action. It does not create new facial
verbs or infer expressions from prose.

## Input

Each event carries:
- `interval.start` and `interval.end`: a positive interval fully inside the shot.
- `expression`: an expression already present in the calibrated CelStudio mapping.
- optional `transition_seconds`: a positive transition duration that must fit inside
  the event interval.

## Safety and behavior

- Unknown expression labels produce a review finding and no action.
- Invalid intervals or transitions produce review findings and are not clamped.
- The compiler keeps the source DirectorPlan immutable and preserves the native
  CelStudio Script schema.
- The current mapping is limited to CelStudio's calibrated expression vocabulary;
  it does not claim support for arbitrary facial muscle controls, blendshapes, or
  phoneme-level lip sync.
- This is a proposed in-memory Script. It still requires native runtime validation
  and a rendered visual review before being treated as an approved take.

## Why this matters

A shot can now schedule an emotional change at a specific point rather than setting
one expression at frame zero. GPT can translate a creator's direction such as
"she tries to stay composed, then her expression shifts to worry" into explicit,
reviewable expression events without fabricating unsupported face controls.
