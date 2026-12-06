# 27. Film-level continuity validation

## Scope

CineStage now exposes `validate_film_continuity(shots)` for ordered DirectorIntent
revisions. The input list order is authoritative; the validator does not sort by
shot IDs, timestamps, or filenames. Pass one scene/sequence at a time.

## Checks

- Character identity: the same actor must retain the same `character_version_id`
  across adjacent shots. Conflicting participant and blocking pins within a shot
  are reported.
- Prop ownership: when a prop has state events in both adjacent shots, the next
  shot must declare its state at `t=0`. Carried ownership must match the prior
  terminal owner/hand. An explicit `unassigned` or `placed_at` state is accepted
  as a deliberate release from the prior actor's possession.
- Camera axis: changing `axis_side` from A to B (or B to A) on the same declared
  axis within the same scene is flagged for review. A scene change resets this
  comparison.

## API

```python
from cinestage.director import validate_film_continuity

findings = validate_film_continuity([shot_intent_1, shot_intent_2])
for finding in findings:
    print(finding.code, finding.severity, finding.message)
```

Each finding includes a stable code, severity, current shot ID, previous shot ID,
field path, and an actionable message.

## Deliberate limitations

- Wardrobe, hair, makeup, injuries, lighting and environment continuity are not
  validated because the current DirectorIntent model does not provide structured
  per-shot values for these properties. Immutable character asset versions help
  preserve identity but are not a substitute for wardrobe-state modeling.
- Gaze direction is not compared automatically: a gaze change can be a valid
  dramatic action. It needs beat/coverage intent before it can be classified.
- If a prop has a state timeline in the previous shot, the next shot must declare
  its state at t=0. Use `unassigned` or `placed_at` when it is intentionally no
  longer held; these explicit release states are accepted, while omission is
  reported because it would otherwise silently drop the prop.
- Axis changes are warnings, not hard failures; intentional crossings and neutral
  resets require director review.
- This module validates intent data only. It does not alter CelStudio scenes or
  create/submit AI generation jobs.
