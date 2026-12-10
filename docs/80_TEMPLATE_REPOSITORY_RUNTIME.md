# Template Repository Runtime Facade

## Purpose

Provide one read-only access layer over three different kinds of reusable production knowledge:

1. Canonical method templates: `data/template-catalog.seed.jsonl`.
2. Film shot camera presets: `templates/film-shot-presets.v1.json`.
3. Preserved ComfyUI workflow descriptors: `templates/ai-video-workflows.catalog.json`.

The original source files remain under `template-sources/`; the facade indexes metadata and does not rewrite source artifacts.

## API

`TemplateRepository.from_directory(root)` loads the four required files (including the canonical schema) and validates the normalized records.

- `get_template(template_id, version=None)`: exact version when provided; otherwise latest known version.
- `get_shot_preset(template_id)`: normalized camera preset.
- `get_workflow(workflow_id)`: imported workflow descriptor.
- `search(category=None, tags=(), query=None)`: category/tag/text search over canonical method templates.
- `search_shot_presets(query=None, tags=())` and `search_workflows(query=None, task=None)`: specialized catalog search.
- `search_all(query=None)`: unified search over all three catalogs; every result carries a `record_type`.
- `recommend_templates(category, required_tags, available_inputs, limit)`: deterministic ranking for explicit shot requirements, with missing required inputs surfaced before human review.
- `recommend_for_shot(intent, available_inputs, limit)`: derives retrieval tags only from explicit fields in a validated `StructuredShotIntent`, then calls the same deterministic recommender.
- `compose_for_shot(intent, available_inputs, limit_per_role)`: assembles a role-based recommendation stack (continuity, scene, character, performance, camera, sound, shot structure), with per-role provenance and a combined missing-input gate.
- `summary()`: counts structured templates, shot presets, imported workflows and workflows marked runtime-tested.

Example:

```python
from pathlib import Path
from cinestage.execution.template_hub import TemplateRepository

repository = TemplateRepository.from_directory(Path("CineStage"))
results = repository.search(
    category="film.shot",
    tags=("continuity",),
    query="last-frame",
)
template = repository.get_template("film.performance.physical_micro_action")
preset = repository.get_shot_preset("film.shot.preset.intimate_close_up")
workflow = repository.get_workflow("comfyui.kling4.i2v")
print(repository.summary())
```

## Safety and lifecycle

- The facade is read-only and treats workflow graphs as inert data.
- Imported workflow JSON is never executed by template search or lookup.
- Every canonical template is validated against `schemas/cinematic-template.schema.json`.
- Workflow descriptors must carry a stable ID, preserved source path and pinned source commit.
- `structured` means schema-normalized; it does not mean provider-compatible or tested.
- A workflow is not `tested` until dependency preflight and an actual runtime fixture pass.
- Applying a shot preset only fills missing camera fields; creator-authored fields win.

## Current baseline

- 20 structured canonical method templates.
- 10 film shot presets.
- 5 imported official ComfyUI workflow graphs.
- 0 workflow graphs runtime-tested.

## Remaining work

1. Add semantic fields for scene, character, prop, costume and audio templates as separate specialized schemas where generic method records are insufficient.
2. Build a Template Hub API/UI with filters, source preview, compatibility and evidence-level badges.
3. Connect visual understanding to template selection, while keeping observations and creator locks separate.
4. Add adapter contracts: template -> StructuredShotIntent -> provider prompt/native animation.
5. Add provider capability and ComfyUI dependency preflight; do not infer execution compatibility from node names alone.
6. Build fixture-based evaluation for prompt output and generated take quality; preserve every evaluation and failure hypothesis.
7. Add human review and promotion workflow: discovered -> extracted -> structured -> reviewed -> tested.

## Test coverage added

The template hub tests validate all 20 JSONL records, search newly extracted production methods, load all three catalog layers, verify unified cross-catalog search, and confirm imported ComfyUI workflows remain explicitly unexecuted.


## Batch 04 — character and scene continuity methods

Three templates were added from the pinned AI Cinematic Pipeline sources:

- `film.character.identity_turnaround_sheet`: canonical physical identity, wardrobe state, seven role-labeled reference views, lock manifest and optional voice metadata. Source: `templates/character-reference-sheet-template.md`.
- `film.scene.visual_bible_lock`: stable scene identity, master/viewpoint references, palette, lighting and fixed prop anchors, with shot-level mutable fields separated. Source: `docs/04-consistency-techniques.md`.
- `film.continuity.generation_state_ledger`: character/scene versions, reference hashes, previous take end-frame handoff and optional provider seed metadata.

Important correction: seed reuse is recorded only as provenance when a provider exposes it. It is not treated as a cross-provider identity or scene consistency guarantee. Stable approved references and explicit handoffs are primary.


## Batch 05 — CineStudio layout-to-video workflow methods

Pinned source: `MachineLearningAmateur/cinestudio@4837bc96c66228f03c5cc3427d655b8071f7b9eb`, preserved at `template-sources/cinestudio/docs__TEMPLATE_GUIDE.md`.

Three additional methods:

- `ai.workflow.layout_look_reference_split`: distinct typed roles for spatial layout, look image, character identity sheet and scene background.
- `ai.workflow.background_backplate_camera_contract`: preflight still backplate vs 360 panorama against static/moving camera.
- `ai.workflow.overlap_clip_motion_handoff`: overlap-aware clip segmentation, motion-safe join windows and held end states.

CineStudio's documented 121-frame clips and 25-frame overlaps at 24fps are retained as source-specific evidence only. The reusable template explicitly requires provider capability negotiation; those exact values are not universal model settings. CineStudio is a Blender/LTX pipeline and these templates are not declared CelStudio-native compatible.


## Batch 06 — deterministic template recommendation

`TemplateRepository.recommend_templates()` now ranks structured/reviewed/tested method templates against explicit category, required tags and available input names.

- Tag matches contribute the primary relevance score; supplied required inputs contribute a secondary score.
- Missing required inputs are returned per candidate.
- Results are labeled `needs_inputs` or `ready_for_review`.
- Discovered/extracted records are not eligible for recommendation.
- The method is deterministic retrieval, not autonomous creative judgment.
- It never executes a workflow or applies a template to a shot.

The caller must obtain the requirements from creator instructions, screenplay/shot metadata or reviewed AI interpretation. It must not fabricate available inputs or silently mark missing references as satisfied.


The shot-intent adapter does not infer that an asset exists. It can identify that a shot has a scene description, subject, action beat, camera instruction, dialogue or reference IDs; the caller still supplies the separately verified `available_inputs` set. Every candidate returns missing required input names and requires review before application.


## Batch 07 — shot template composition

The first composition pass builds a role-based recommendation plan from one validated `StructuredShotIntent`.

- Roles: continuity, scene, character, performance, camera, sound and shot structure.
- Each role selects the highest-ranked eligible template from the deterministic candidate list; a template is not selected twice.
- The result records template ID/version, matched tags, source URL/commit and missing required inputs.
- Creator-locked visual facts, creator constraints, forbidden changes and source reference IDs are copied into a separate lock manifest.
- Required roles are derived only from explicit intent fields; optional domains such as sound do not become blockers on silent shots. Missing required roles produce `needs_templates`; unresolved required input names produce `needs_inputs`; only a complete selected stack becomes `ready_for_review`. The result always requires creator review.
- No prompt compilation, asset creation, graph execution or media generation occurs in this stage.

This is a composition proposal, not yet an executable production graph. The next integration stage must bind each required input to a real approved asset or creator decision, then pass the reviewed shot intent to the provider-neutral prompt compiler and the CelStudio native-animation compiler.


### Batch 08 — required-role readiness gate

`compose_for_shot()` now reports `required_roles` and `missing_roles`. Scene, character, performance, camera, sound, continuity and shot-structure roles become required only when the corresponding intent fields explicitly call for them. A composition with a missing required role is marked `needs_templates`, preventing an incomplete stack from appearing review-ready. Missing required inputs retain higher priority as `needs_inputs`.

This is still an intermediate guard: `available_inputs` is a caller-supplied set of names, not proof that real approved media exists. The next stage is a content-addressed asset manifest resolver that validates asset identity, hash, approval, role and version before it supplies available inputs.


### Batch 09 — Asset Bible input binding

Added `template_asset_binding.py` to convert template input requirements into verifiable bindings. Visual inputs require an explicit entity ID, expected asset kind and reference ID; the resolver checks active version, approval, continuity lock, content-addressed SHA-256 and a provider-resolved HTTPS media URI. Text/decision inputs are satisfied only by a non-empty explicit creator decision. Duplicate asset reuse, undeclared inputs, mismatched asset kinds and unapproved references fail closed.

The result returns `available_inputs` only after validation, plus a typed record of the bound asset/version/reference/hash and unresolved input names. This adapter is not yet wired into `compose_for_shot()` or the generation worker; that integration must consume this result rather than arbitrary caller-provided input-name strings.


### Batch 10 — Asset Bible-gated composition and multi-view references

compose_for_shot_with_assets() now provides the safe composition entry point: it drafts the role stack, derives required input names from the selected canonical templates, resolves those names through the Asset Bible binder, and recomposes using only the binder-produced available-input set. Missing evidence remains needs_inputs; the result includes bound asset/version/reference/hash/provider-URI records and explicit creator decisions. It still does not execute generation.

The binder supports multi-view image-set inputs through explicit allow_multiple bindings, while rejecting repeated references within one input. Stable reference_id values are treated as opaque identifiers; SHA-256 remains a separate integrity field. A single asset/reference may legitimately serve more than one named template input when the composition requires it.

Important limitation: template input kinds are currently validated by explicit caller-supplied AssetKind bindings. A follow-up should compile each template's declared input kind (image, image_set, stable_id, seconds, story_intent, etc.) into typed binding requirements so callers cannot accidentally bind an environment image where a character image is expected or satisfy a non-media field with an arbitrary string.
