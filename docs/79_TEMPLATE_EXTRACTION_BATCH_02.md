# Template Repository — Extraction Batch 02

Date: 2026-12-10  
Branch: `work/template-workflow-intelligence`  
Catalog: `data/template-catalog.seed.jsonl`  
Canonical schema: `schemas/cinematic-template.schema.json`

## What was added

Six normalized method templates were extracted in Batch 02, followed by four additional production templates in Batch 03. from pinned source files. These are not claimed to be verbatim creator prompts. The original prompt field remains null; source intent and CineStage analysis are stored separately.

| Template ID | Source | Reusable production method |
|---|---|---|
| `film.performance.physical_micro_action` | AI Cinematic Pipeline, `docs/03-prompt-writing-guide.md` | Translate emotion into visible facial/body/gaze behavior and deliberate stillness. |
| `film.blocking.absolute_spatial_layout` | AI Cinematic Pipeline, same guide | Lock multi-character positions, facing, distances, occlusion, prop relation and camera position. |
| `film.continuity.last_frame_chaining` | AI Cinematic Pipeline, `docs/04-consistency-techniques.md` | Bind the previous take's final frame as the next shot's start reference. |
| `film.visual_contract.immutable_mutable_layers` | AI Cinematic Pipeline, same consistency guide | Separate stable identity/style/location facts from shot-level variables. |
| `film.preproduction.visual_contract` | ShotLoom, `shotloom-visual-contract` skill | Define measurable film-wide rules for frame, palette, lighting, characters, spaces, props and allowed variation. |
| `film.workflow.video_task_card` | ShotLoom, `shotloom-video-task-cards` skill | Turn approved storyboard and approved assets into bounded video tasks with roles, phases, end state and acceptance checks. |

## Pinned source references

- AI Cinematic Pipeline: `billpar/ai-cinematic-pipeline@ed7e28652214b4f3b7fd147e2980596f02b8e2ca`
  - [Prompt writing guide](https://github.com/billpar/ai-cinematic-pipeline/blob/ed7e28652214b4f3b7fd147e2980596f02b8e2ca/docs/03-prompt-writing-guide.md)
  - [Consistency techniques](https://github.com/billpar/ai-cinematic-pipeline/blob/ed7e28652214b4f3b7fd147e2980596f02b8e2ca/docs/04-consistency-techniques.md)
- ShotLoom: `bohu6888/shotloom@88342af95850f4b987252cfefaeec977339c5bb5`
  - [Visual contract skill](https://github.com/bohu6888/shotloom/blob/88342af95850f4b987252cfefaeec977339c5bb5/skills/shotloom-visual-contract/SKILL.md)
  - [Video task card skill](https://github.com/bohu6888/shotloom/blob/88342af95850f4b987252cfefaeec977339c5bb5/skills/shotloom-video-task-cards/SKILL.md)

## Extraction rules

1. Preserve exact source repository, commit, path and URL.
2. Keep source prompt text, creator intent, observed output and CineStage analysis in separate fields.
3. Do not fabricate a recovered prompt where the source only explains a method.
4. Convert source guidance into typed inputs, parameters and outputs.
5. Record compatibility as provider-neutral/native candidate until adapters are actually tested.
6. `structured` means normalized and schema-shaped, not executable or quality-validated.
7. Never promote a template to `tested` without automated tests against its actual adapter/runtime.

## CineStage integration intent

- Physical micro-actions -> `PerformanceEvent` and native face/gaze/action events.
- Absolute blocking -> structured spatial layout, eyelines, occlusion and continuity checks.
- Last-frame chaining -> ShotTake-to-ShotTake asset binding with immutable frame hash.
- Immutable/mutable layers -> VisualStyleBible + SceneEntity locks + shot-specific delta.
- Visual contract -> project-level production contract inherited by scenes and shots.
- Video task card -> provider-neutral execution package and review checklist.

The ten records are method templates in the catalog. They do not yet execute a provider job or automatically invoke a vision model. Their adapter status remains untested until the corresponding integration tests and real provider/native runtime checks exist.

## Repository baseline after this batch

- 10 film shot presets in `templates/film-shot-presets.v1.json`.
- 5 official ComfyUI workflow graphs cataloged in `templates/ai-video-workflows.catalog.json` (imported, not executed).
- 14 JSONL template records in `data/template-catalog.seed.jsonl` (4 initial records + 10 extracted method templates).


## Batch 03 additions

Four further records were added from the pinned ShotLoom and AI Cinematic Pipeline sources:

| Template ID | Source | Reusable production method |
|---|---|---|
| `film.preproduction.director_storyboard` | ShotLoom storyboard skill | Director-ready shot table, continuity plan and asset dependencies. |
| `film.asset.static_asset_brief` | ShotLoom asset-brief skill | Static character/location/prop reference briefs with acceptance checks. |
| `film.review.execution_review` | ShotLoom execution-review skill | Evidence-based pass/revise/replace and minimal targeted retry. |
| `film.shot.beat_prompt_structure` | AI Cinematic Pipeline prompt template | One bounded time-coded beat with one camera behavior and one main action. |

Additional source links:
- [ShotLoom storyboard](https://github.com/bohu6888/shotloom/blob/88342af95850f4b987252cfefaeec977339c5bb5/skills/shotloom-storyboard/SKILL.md)
- [ShotLoom asset brief](https://github.com/bohu6888/shotloom/blob/88342af95850f4b987252cfefaeec977339c5bb5/skills/shotloom-asset-brief/SKILL.md)
- [ShotLoom execution review](https://github.com/bohu6888/shotloom/blob/88342af95850f4b987252cfefaeec977339c5bb5/skills/shotloom-execution-review/SKILL.md)
- [AI Cinematic Pipeline prompt template](https://github.com/billpar/ai-cinematic-pipeline/blob/ed7e28652214b4f3b7fd147e2980596f02b8e2ca/templates/prompt-template.md)

A read-only `TemplateRepository` facade now loads all three catalog layers, validates the JSONL records, indexes IDs, searches category/tags/query and reports catalog counts. See `docs/80_TEMPLATE_REPOSITORY_RUNTIME.md`.
