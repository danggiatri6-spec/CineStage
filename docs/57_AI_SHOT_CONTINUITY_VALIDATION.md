# AI shot continuity validation

The AI control pipeline now has a deterministic cross-shot validator for continuity groups. It is deliberately separate from provider capability negotiation and does not claim to measure visual similarity.

## Enforced rules

- A sequence belongs to exactly one project and episode.
- Shot IDs are unique.
- Declared previous/next links point to the immediately adjacent shot, remain inside the same continuity group, and are reciprocal.
- If an actor appears in multiple shots of one continuity group, the character reference must retain the same asset ID, version ID, SHA-256 and URI.
- An actor may be absent from an individual shot.
- An intentional visual-version change must be represented by a different continuity group until an explicit, reviewed change-event model exists.

The validator consumes already-resolved ShotControlManifest objects. It never chooses a character asset, infers a wardrobe change, or fabricates a reference. The caller must run it before provider submission. It complements, but does not replace, canonical frame-timeline validation and provider capability negotiation.
