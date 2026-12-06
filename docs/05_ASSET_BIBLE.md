# 05 · Asset Bible

## Asset types
Character, location, prop, wardrobe/costume, vehicle, creature, visual style, reference image, sound identity and reusable set dressing.

## Character record
Stable character ID; display name; canonical description; age range where relevant; body/face/hair descriptors; distinguishing traits; voice/performance notes; wardrobe links; approved reference images; exclusions; version and approval state.

## Location record
Stable location ID; layout and geography; architectural/material cues; time-of-day variants; lighting references; camera-friendly landmarks; entrance/exit positions; continuity constraints.

## Prop record
Stable ID; shape/material/color/scale; ownership/holder; handoff rules; state changes; reference images; version.

## Versioning rules
- IDs remain stable; versions are immutable.
- Never overwrite approved reference files.
- New edits create a new version with parent lineage.
- Shots pin exact asset versions or explicitly track latest-approved references.
- Changing a character's appearance must not silently alter existing approved shots.
- Record who approved a version and when.

## Reference sets
Support canonical front/three-quarter/profile/full-body views and expression/wardrobe variations where useful. Reference images need roles, not just filenames. Track source, crop, image dimensions, prompt, model and approval status.

## Consistency
Prompt assembly must include relevant identity constraints, wardrobe and scene context without dumping every asset detail into every request. Resolve conflicts explicitly and show the director which reference won.

## Storage and provenance
Store binary files outside the relational database; persist hash, MIME type, dimensions/duration, path/object key, parent asset/version and generation provenance. Never commit private user assets to the public repository.
