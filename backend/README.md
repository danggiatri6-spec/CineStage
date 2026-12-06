# CineStage Backend — Director Core v1

Python 3.11+ backend foundation for the Director Intent contract.

## Install and test

From this directory:

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

## Current API

```python
from cinestage.director import parse_director_intent

intent = parse_director_intent(payload)
```

The parser applies the checked-in Draft 2020-12 JSON Schema first, then cross-field
semantic checks, and finally constructs the Pydantic v2 envelope. Do not use
`DirectorIntent.model_validate()` as a substitute for the full contract validator.

## Validation boundary

Implemented:
- Draft 2020-12 schema validation with date/UUID format checking
- unique participant actor IDs
- actor/entity references in performance, blocking, interactions, beats and camera
- shot-duration bounds for intervals and explicit event times
- normalized non-zero quaternions (1e-3 norm tolerance)
- handoff completion time within its interaction interval
- sequential handoff source/recipient continuity and overlapping transition checks
- validation does not silently promote interaction status from `declared` to `validated`

Known v1 limitations:
- The current contract has no explicit initial prop-owner state event. Ownership-chain
  validation therefore verifies continuity between declared handoffs, but cannot prove
  the initial owner without a future prop-state timeline field.
- Spatial reachability, contact geometry, occlusion, camera-axis crossing and
  screen-space composition require the deterministic Stage solver / Vision review;
  they are not claimed by this data validator.
- The Pydantic model is a strict top-level typed envelope. The checked-in JSON Schema
  remains authoritative for nested structures; deeper typed Pydantic models are the
  next implementation step.
- Approved/locked revision immutability and revision persistence are not implemented yet.

## Contract source

`../schemas/director_intent.v1.schema.json` is the normative structural contract.
The two-person handoff fixture is copied into `tests/fixtures` for regression tests.
