# 09 · Continuity Engine

## Scope
Detect and explain inconsistencies across shots and takes. It is an assistant for review, not an automatic editor that silently rewrites content.

## Dimensions
- Character identity and appearance.
- Wardrobe, hair, makeup and accessories.
- Location geography, lighting and time-of-day.
- Prop identity, ownership, hand and state.
- Screen direction, eyeline and partner attention.
- Character position and movement across cuts.
- Action and dialogue timing.
- Camera axis, shot scale and spatial relations.
- Audio ambience and voice continuity.

## Pipeline
Extract shot metadata and visual/audio observations → compare against pinned asset versions and director plan → score each finding with evidence/timecodes → present severity and confidence → director resolves, waives or requests regeneration.

## Findings
Each finding includes category, severity, confidence, affected shots/timecodes, expected state, observed state, evidence artifact and suggested correction. Never present uncertain model inference as fact.

## Acceptance
Allow project-level rules, scene-specific exceptions and explicit director overrides. Overrides are versioned and visible in review history.
