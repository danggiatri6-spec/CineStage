# Conservative Screenplay Text Ingestion

CineStage now has an initial deterministic text-ingestion seam at
`POST /api/v1/director/parse-screenplay-text`.

## Supported input

- Scene headings beginning with `INT.`, `EXT.`, `INT/EXT.`, or `I/E.`.
- Uppercase screenplay character cues.
- Dialogue blocks and optional parenthetical delivery notes.
- Action paragraphs.
- Explicit caller-provided character-name to actor-ID mappings.
- Optional scene-ID to CelStudio set-ID mappings.

The endpoint converts the parsed screenplay into the existing structured
screenplay planner and returns review-required DirectorPlans. Shot timing,
coverage, and IDs continue to be produced by the deterministic planner.

## Safety and current limits

- Unknown character cues fail with HTTP 422; no actor IDs or character assets
  are fabricated.
- Scene headings are required.
- A scene without an explicitly mapped dialogue participant is rejected rather
  than guessing who performs its action paragraphs.
- Action paragraphs are descriptive text only; the parser does not infer
  choreography, blocking, props, emotion, or camera movement from prose.
- Character and set mappings remain provisional until the director reviews
  and resolves actual CelStudio assets.
- This is a constrained screenplay-format parser, not an LLM and not a general
  natural-language understanding system. Unsupported or ambiguous layouts
  should use the existing structured screenplay endpoint or be normalized by
  an optional upstream language-model adapter.

## Example request

```json
{
  "screenplay_id": "pilot",
  "text": "INT. KITCHEN - NIGHT\\n\\nALICE\\nWhere were you?\\n\\nBOB\\nAt home.",
  "actor_id_by_name": {
    "ALICE": "actor-alice",
    "BOB": "actor-bob"
  },
  "set_id_by_scene": {
    "scene-001": "kitchen-set"
  }
}
```

The response remains `review_required`; it is not automatically imported into
a production episode or sent to a video provider.


## Direct screenplay-to-coverage endpoint

For callers that want the complete deterministic planning pass in one request,
use `POST /api/v1/director/plan-screenplay-text-coverage`. It performs the
same conservative parse, creates the review-required beat plans, and expands
them into the canonical frame-based coverage sequence. Optional
`coverage_selection` keys are source beat shot IDs and values are ordered
coverage-role lists. The returned timeline has an explicit frame count, and
every shot carries an exclusive `start_frame` / `end_frame` interval.

The endpoint still does not resolve real character/set versions or submit any
provider job. The resulting plans retain unresolved asset constraints until
the caller supplies and reviews actual asset mappings.
