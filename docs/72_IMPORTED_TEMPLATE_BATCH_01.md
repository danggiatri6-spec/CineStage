# Imported Template Batch 01

Snapshot date: 2026-12-10

This batch preserves source text/JSON from three public repositories and adds a normalized shot-preset catalog. Source snapshots are research inputs, not claims of runtime compatibility.

## 1. AI Cinematic Pipeline

Repository: https://github.com/billpar/ai-cinematic-pipeline
Pinned commit: `ed7e28652214b4f3b7fd147e2980596f02b8e2ca`

Imported source snapshots under `template-sources/ai-cinematic-pipeline/`:
- `templates__character-reference-sheet-template.md`
- `templates__prompt-template.md`
- `templates__shot-list-template.csv`
- `templates__shot-preset-library.md`
- `docs__03-prompt-writing-guide.md`
- `docs__04-consistency-techniques.md`
- `docs__07-worked-example.md`

The source Prompt template organizes each beat around time range, shot size/lens/aperture, camera behavior, visible physical action, spatial blocking, physical expression, spoken-dialogue beats, sound and setting. It explicitly separates voiceover from in-clip dialogue and discourages multiple camera/action instructions in one beat.

The shot-preset library was normalized into `templates/film-shot-presets.v1.json` (10 presets):
1. Intimate Close-Up
2. Power Dynamic
3. Tension Static
4. Emotional Break
5. Distance Wide
6. Establishing Wide
7. Tracking Follow
8. Reveal Pull-Back
9. Over-the-Shoulder Dialogue
10. Macro Detail

The normalized records retain the original camera block, author-stated use case, focal length/aperture where present, and a proposed provider-neutral parameter mapping. Native runtime support remains unverified until a CelStudio Stage camera adapter test exists.

## 2. ShotLoom

Repository: https://github.com/bohu6888/shotloom
Pinned commit: `88342af95850f4b987252cfefaeec977339c5bb5`
Repository describes itself as Apache-2.0 and provides a seven-skill production workflow plus an end-to-end miniature example.

Imported source snapshots under `template-sources/shotloom/`:
- storyboard skill
- visual-contract skill
- asset-brief skill
- video-task-card skill
- execution-review skill
- example storyboard
- example visual contract
- example video tasks
- example asset brief

Key design pattern: every stage hands off a reviewable artifact. Story, director storyboard, visual contract, asset brief, video task cards and execution review are explicit boundaries. CineStage should adapt this as a workflow contract, not simply copy a sequence of chat prompts.

## 3. CineStudio

Repository: https://github.com/MachineLearningAmateur/cinestudio
Pinned commit: `4837bc96c66228f03c5cc3427d655b8071f7b9eb`

Imported source JSON:
- `template-sources/cinestudio/templates__shan_shen_bu_balls__shot.json`
- `template-sources/cinestudio/backgrounds__gym_noir_comfyui__bg.json`

The sample shot manifest carries a complete 11.5-second / 276-frame shot description, character and prop inventory, static-camera state, timeline events, clip contexts and per-clip action descriptions. Its background manifest carries the set description, visual style, source prompt, camera geometry, lens, resolution, region coordinates, seed and edit history.

The associated `.blend` files are multi-megabyte binary Blender assets and are not copied into this text-only source snapshot. They remain linked to their upstream repository and require a Blender compatibility/runtime review before any conversion. These assets are not directly executable by CelStudio.


## 4. Official ComfyUI video workflows

Repository: https://github.com/Comfy-Org/workflow_templates
Pinned commit: `122c445307a8af3e48d1e62e95e75b7bfa521ece`

Five actual ComfyUI UI-format JSON graphs were preserved under `template-sources/comfyui/` and indexed in `templates/ai-video-workflows.catalog.json`:
- `api_seedance2_0_r2v_real_human.json`: reference-to-video with image/video/audio/reference-asset inputs and real-human asset grouping nodes.
- `api_ltx2_5_i2v.json`: LTX 2.5 image-to-video, with optional last-frame input and video save node.
- `api_kling4_i2v.json`: Kling 4 image-to-video, with first/middle/last frame inputs and a multi-shot timed prompt example.
- `api_bytedance_seedance2_5_flash_i2v.json`: Seedance 2.5 Flash reference workflow with multiple reference modalities.
- `api_seedance2_5_blockout_to_video.json`: Seedance 2.5 blockout-to-video, using a grey-box reference video as authority for camera path, shot order and pacing, with named image references for character/environment/props and a sound-aware prompt.

The official templates demonstrate an important architecture: camera/blocking/timing can be supplied by a reference video, while image references supply identity and appearance. CineStage should preserve these reference roles as typed inputs rather than concatenate them into an undifferentiated prompt.

The raw graphs are UI-format ComfyUI workflows, not the API prompt graph format. The existing safe importer parses them as inert JSON, records node classes and unresolved node dependencies, and does not execute nodes or download model weights. Five source graphs are imported but not executed; their provider nodes and account/credit requirements must be resolved in the user's ComfyUI environment.

## 5. CineStage implementation in this batch

- `schemas/cinematic-template.schema.json`: canonical record validation.
- `data/template-catalog.seed.jsonl`: four initial method-derived records.
- `templates/film-shot-presets.v1.json`: ten normalized camera presets.
- `backend/src/cinestage/execution/template_hub.py`: JSONL/schema validation, preset catalog loading, search and application to `StructuredShotIntent`.
- `backend/src/cinestage/execution/structured_prompt_compiler.py`: camera plan now carries focal length, aperture and notes into the camera prompt section.
- `backend/tests/test_template_hub.py`: catalog, search, schema and creator-override tests.

Preset application fills only empty camera fields. It never overwrites a camera instruction already supplied by the creator. It adds a review note so an inferred template choice remains visible.

## 5. Not yet done

- No imported template is marked runtime-tested.
- No Blender binary has been converted to CelStudio format.
- No ComfyUI video workflow JSON has yet been ingested in this batch.
- No live image/video provider or vision model is invoked by the Template Hub.
- The source catalog still needs a repository crawler, scheduled update detection and model/node dependency resolution.
