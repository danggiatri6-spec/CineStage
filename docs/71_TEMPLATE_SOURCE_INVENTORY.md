# First-party source inventory (batch 1)

Discovery was verified against GitHub Contents API on 2026-12-10. These are source pointers, not claims that assets have already been imported or tested. Pinning is by file blob SHA where available; repository HEAD commit must still be recorded by the automated importer before bulk ingestion.

## A. AI Cinematic Pipeline

Repository: https://github.com/billpar/ai-cinematic-pipeline

Confirmed root contains `assets/`, `docs/`, `scripts/`, `templates/`, README and LICENSE.

Confirmed template files:
| File | Blob SHA | Intended extraction |
|---|---|---|
| [character-reference-sheet-template.md](https://github.com/billpar/ai-cinematic-pipeline/blob/main/templates/character-reference-sheet-template.md) | `23bcafea12f0d9e95b0b36503bf9eae359e6a0ae` | character identity/reference sheet |
| [prompt-template.md](https://github.com/billpar/ai-cinematic-pipeline/blob/main/templates/prompt-template.md) | `898745ef836b28030a1fe02209689cd7dca83d33` | prompt section structure |
| [shot-list-template.csv](https://github.com/billpar/ai-cinematic-pipeline/blob/main/templates/shot-list-template.csv) | `c01f0a3576741f7e39fa5847d96ef3791825ee46` | shot schema and production tracking |
| [shot-preset-library.md](https://github.com/billpar/ai-cinematic-pipeline/blob/main/templates/shot-preset-library.md) | `ac52752687df4b19794f850e62d1d659e3860c88` | reusable shot/preset ideas |

High-value docs:
- [prompt writing guide](https://github.com/billpar/ai-cinematic-pipeline/blob/main/docs/03-prompt-writing-guide.md)
- [consistency techniques](https://github.com/billpar/ai-cinematic-pipeline/blob/main/docs/04-consistency-techniques.md)
- [worked example](https://github.com/billpar/ai-cinematic-pipeline/blob/main/docs/07-worked-example.md)

## B. ShotLoom

Repository: https://github.com/bohu6888/shotloom

Confirmed root includes README, Chinese README, LICENSE and project documentation. Next extraction pass should inspect actual `templates/`, `skills/`, and `examples/` directories rather than assume every path exists.

## C. CineStudio

Repository: https://github.com/MachineLearningAmateur/cinestudio

Confirmed root includes:
- `characters/`
- `backgrounds/`
- `blender_lib/`
- `bpy_jobs/`
- `cinestudio/`
- `docs/`

This is valuable as a reusable scene/character/camera production system. Next extraction pass should inspect the character/background manifests, Blender shot presets and camera control implementation. It is not automatically a CelStudio-compatible asset format.

## D. ComfyUI official workflow templates

Repository: https://github.com/Comfy-Org/workflow_templates

Confirmed `templates/` directory contains paired workflow JSON and preview images. Example verified JSON assets:
- [Hunyuan 3D v2.1](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/3d_hunyuan3d-v2.1.json), blob `b1cd4ff874b298a509e3d0910d105e1f83b558ca`.
- [Hunyuan image-to-model](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/3d_hunyuan3d_image_to_model.json), blob `d56445b10bc4e86c2927100abc9f196be0f6106e`.
- [Hunyuan multiview-to-model](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/3d_hunyuan3d_multiview_to_model.json), blob `1e8f56a35cbadbea81953000b9582811554d63f0`.

These examples prove the repository contains actual graph JSON, but the three listed are 3D asset workflows, not the priority video templates. The importer should filter for video/image-to-video workflows and their model/node dependencies before ingesting.

## Immediate next extraction batch

1. Fetch the four AI Cinematic Pipeline template files and normalize their fields into CineStage records.
2. Inspect ShotLoom directories and CineStudio's shot/camera templates.
3. Search ComfyUI official workflow tree for Wan/LTX/Seedance-compatible or other video workflows; import only exact JSON files with dependency manifests.
4. Keep the source workflow JSON intact; add a CineStage adapter descriptor beside it.
5. Run parser validation, dependency resolution and native/provider capability checks before marking anything executable.


## Extraction status update — 2026-12-10

The follow-up pass has now fetched and preserved the following source files under
`template-sources/` at pinned commits:

### AI Cinematic Pipeline

Commit: `ed7e28652214b4f3b7fd147e2980596f02b8e2ca`

- `docs/03-prompt-writing-guide.md`
- `docs/04-consistency-techniques.md`
- `docs/07-worked-example.md`
- `templates/prompt-template.md`
- `templates/shot-preset-library.md`
- `templates/shot-list-template.csv`

### ShotLoom

Commit: `88342af95850f4b987252cfefaeec977339c5bb5`

- `skills/shotloom-visual-contract/SKILL.md`
- `skills/shotloom-storyboard/SKILL.md`
- `skills/shotloom-asset-brief/SKILL.md`
- `skills/shotloom-video-task-cards/SKILL.md`
- `skills/shotloom-execution-review/SKILL.md`
- `examples/the-last-projection/visual-contract.md`
- `examples/the-last-projection/storyboard.md`
- `examples/the-last-projection/assets.md`

These source files have been normalized into the canonical template catalog. The extraction
is method-level; it does not claim that every example brief is a general-purpose prompt or
that the templates have passed provider/runtime tests. See
`docs/79_TEMPLATE_EXTRACTION_BATCH_02.md` and `docs/80_TEMPLATE_REPOSITORY_RUNTIME.md`.
