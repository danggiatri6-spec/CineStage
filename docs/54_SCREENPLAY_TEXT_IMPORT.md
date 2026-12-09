# Screenplay Text Import (MVP)

The Director Studio accepts screenplay text through `POST /api/v1/director/parse-screenplay-text`.

## Supported explicit conventions

- English scene headings: `INT. ROOM - NIGHT`, `EXT. STREET - DAY`.
- Chinese scene headings: `内景：客厅 - 夜`, `外景：街道 - 日`, `場景：辦公室`.
- Dialogue cues: `ALICE: Where were you?`, `张三：你去哪了？`.
- Uppercase standalone English character cues followed by a dialogue line.
- Other non-empty lines are retained as action beats.

The Studio provides a text field and an explicit “parse text” action. Parsed JSON is shown in the editable screenplay structure field; the creator then generates coverage and reviews each shot.

## Safety and interpretation boundary

This is a deterministic format parser, not a semantic screenplay understanding model. It does not infer:
- whether two differently written names refer to the same person;
- character-to-Asset-Bible identity mappings;
- blocking, eyelines, physical interactions, or emotional intent;
- scene geography, wardrobe, props, or camera coverage.

Every parsed result is marked `review_required`. Inputs without explicit scene headings or explicit character cues are rejected instead of guessed. Before importing into an Episode, map provisional actor IDs to existing character assets and provide calibrated 2D projection data.

## Next evolution

An optional LLM screenplay interpreter can later produce the same structured schema. The deterministic planner, coverage generator, approval gate, and CelStudio import remain the authoritative downstream pipeline regardless of which parser is used.
