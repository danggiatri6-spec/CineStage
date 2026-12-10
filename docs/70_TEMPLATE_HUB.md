# CineStage Template Hub

## Purpose

The Template Hub is the curated, versioned source of reusable filmmaking knowledge and executable workflow assets. It is not a bookmark list and it is not a prompt-only library.

A template may compile to one or more targets:
- CelStudio native animation (blocking, actor motion, gaze, expression, camera, lighting, FX).
- Provider-neutral structured shot intent.
- Provider-specific AI image/video workflow or prompt recipe.
- Production planning artifacts (character bible, location bible, shot list, continuity sheet).

## Evidence and provenance rules

Keep four evidence layers separate:
1. **Source**: exact original prompt, workflow JSON, source URL, creator, project, retrieval date and source access status.
2. **Intent**: creator's stated target effect; never infer this from the prompt alone and label missing data.
3. **Observed result**: what can actually be seen/heard in the output, including defects.
4. **Analysis**: GPT interpretation, confidence, hypotheses, reusable pattern and failure diagnosis.

Never rewrite an original prompt in place. Store normalized/translated text in separate fields and retain a content hash for source bytes. A public web page is not automatically a downloadable or reusable open-source asset. Record access status without making licensing a blocker for research collection.

## Template taxonomy

- `film.preproduction`: story bible, character, costume, location, prop, continuity.
- `film.shot`: composition, blocking, lens, camera movement, lighting, timed action, performance.
- `ai.prompt`: text-to-image, image-to-video, video-to-video, first/last-frame, multi-reference.
- `ai.workflow`: ComfyUI graphs, model nodes, dependencies, input/output contracts.
- `native.animation`: actor blocking, body action, gaze, expression, secondary motion, camera, stage, FX.
- `post.audio`: dialogue, voice, ambience, Foley, music, mix and synchronization.

## Canonical record

See `schemas/cinematic-template.schema.json`. Each record has stable ID/version, category/tags, source provenance, evidence layers, required inputs, parameters, outputs, compatibility, validation and target adapters.

## Import pipeline

1. Discover repositories/projects and record repository metadata.
2. Enumerate candidate assets (README, docs, template directories, JSON workflow files, prompt files, example projects).
3. Fetch text assets and parse JSON/YAML/Markdown; binary assets are referenced by URL/hash and are not silently discarded.
4. Preserve raw bytes/text and compute SHA-256; capture file path, revision/commit and source URL.
5. Extract source prompt and author-stated effect separately from model interpretation.
6. Normalize into canonical records; unresolved fields remain null/unknown.
7. Validate schema, dependencies, model identifiers, required inputs and output contract.
8. Run static checks; only mark executable after a target adapter test.
9. Publish to local/project template index with provenance and compatibility metadata.

## Quality levels

- `discovered`: repository/file found, not yet inspected.
- `extracted`: raw content captured and provenance recorded.
- `structured`: canonical record validates.
- `reviewed`: human or curator reviewed source/intent/result separation.
- `tested`: adapter successfully validated or rendered a fixture.
- `deprecated`: superseded or incompatible; retain history.

Never label a template tested merely because its JSON parses.

## MVP acceptance criteria

- Search/filter by task, shot size, camera move, acting beat, visual style, model/provider and native capability.
- Preview source and normalized template side-by-side.
- Apply a template without overwriting locked facts from storyboard/keyframe references.
- User can override all inferred details; ambiguous interpretations are surfaced.
- Compile the same canonical shot intent to native animation and AI-provider recipes.
- Store version, source hash, applied parameters, output/take IDs and failure feedback.

## Initial collection targets

The first collection batch should inspect:
- `billpar/ai-cinematic-pipeline`: film production structures and shot prompts.
- `bohu6888/shotloom`: project templates, skills and example projects.
- `MachineLearningAmateur/cinestudio`: reusable shot/camera/blocking templates.
- `Comfy-Org/workflow_templates`: official ComfyUI workflow assets.
- `OpenSourceFilms/opensourcefilms-comfyui-workflows`: VFX and production graphs.
- `pjazdzyk/sns-comfy-ui-workflows`: character consistency and image/video workflows.

Repository presence is a discovery lead, not proof that every file is downloadable, portable or compatible. The importer must inspect actual tree contents and pin each extraction to a commit SHA.

## Relationship to existing CineStage modules

- `PromptCaseStudy`: source prompt, intended effect, observed result and GPT analysis.
- `StructuredShotIntent`: canonical per-shot creative intent.
- `PromptRecipe`: provider/model-specific prompt compilation.
- `VisualStyleBible`: project-level style invariants.
- Native animation compiler: translates supported shot intent into CelStudio actions.

The Template Hub indexes and connects these modules; it must not duplicate their domain models.

## Current repository implementation

The read-only `TemplateRepository` facade in
`backend/src/cinestage/execution/template_hub.py` loads the canonical JSONL records,
film shot presets and preserved ComfyUI workflow catalog from a repository directory.
It validates the normalized records against the JSON Schema, indexes stable IDs and
versions, supports category/tag/query search, and exposes a catalog summary.

Current checked-in baseline on `work/template-workflow-intelligence`:

- 14 structured JSONL templates (method-derived and workflow metadata).
- 10 normalized film shot presets.
- 5 pinned official ComfyUI workflow graphs, all marked `imported_not_executed`.
- 0 ComfyUI workflow graphs marked runtime-tested.

The facade is read-only. It does not execute imported graphs, invoke vision models, call
video providers, or claim that a schema-valid template has passed production evaluation.
