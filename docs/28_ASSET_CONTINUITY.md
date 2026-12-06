# 28. Version-pinned character and scene continuity

## Contract

`cinestage.director.asset_continuity` introduces immutable, typed continuity
snapshots without silently extending or breaking DirectorIntent v1.
Each shot snapshot pins character, wardrobe, appearance, makeup and injury-state
versions, plus set, dressing and lighting-state versions.

## Explicit changes

Adjacent shots in the same scene are compared in caller-supplied editorial order.
Any changed version is an error unless the current snapshot lists the exact
changed field path in `intentional_changes`, for example:

`characters.alice.wardrobe_version_id`

This makes a costume change an explicit director decision rather than an
accidental model drift. Scene-state checks reset when `scene_id` changes.

## Example

```python
from cinestage.director.asset_continuity import (
    AssetContinuitySnapshot, validate_asset_continuity,
)

findings = validate_asset_continuity([snapshot_01, snapshot_02])
```

## Limitations and integration boundary

- These are version references, not image embeddings or visual recognition.
- The contract does not yet create asset files, generate reference images, or
  modify CelStudio project scripts.
- Existing DirectorIntent v1 remains unchanged. A later migration can attach
  snapshot IDs to approved shot revisions after the asset registry is built.
