# Open-source Structured Prompt Generation Research

Research date: 2026-12-10

This document records source-backed candidates for CineStage's structured prompt compiler. A repository being public does not mean its model prompts, generated outputs, training data, or third-party assets are unrestricted. Preserve source URL, revision, license and attribution separately for every imported item.

## Shortlist

| Project | Verified public capability | Reusable engineering idea | Limits / caution |
|---|---|---|---|
| [Slate](https://github.com/wassermanproductions/slate) | Film bible, scene/shot hierarchy, structured Subject/Composition/Lighting/Camera/Style/Mood, shot controls, coverage plans, continuity chunks, references, model-specific compile and preflight | Best reference for the human-facing film prompt workbench and project-wide context | macOS-oriented application; inspect actual compiler and model limit tables before porting. Apache-2.0 stated in repository |
| [Shotkit](https://github.com/whystrohm/shotkit) | Script/footage to storyboard and shots.json; separate visual-prompt-forge and visual-asset-critic skills; multiple model formats; per-shot critique/revision; input hashes and immutable rounds | Strong example of machine-readable shot plan + prompt compiler + evaluation loop | Agent-skill workflow, not a drop-in CineStage backend. Apache-2.0 stated in repository |
| [video-director](https://github.com/uniqaiapp/video-director) | One-line brief to timed storyboard and model-ready prompt; model capability checks and documented model limits; test runner and examples | Compact reference for timed beats, model adapters, constraints and prompt linting | Small project; do not assume its model capability table stays current. MIT code; references vocabulary CC BY 4.0 per repository |
| [ComfyUI-H3-VisionPromptor](https://github.com/benjiyaya/ComfyUI-H3-VisionPromptor) | Optional reference images -> local VLM analysis -> structured MiniMax H3 prompt with shot/camera/dialogue/sound/music fields; deterministic post-processing and validation | Reference image analysis separated from prompt writing; post-generation repair/trim/validation | H3-specific output, ComfyUI V3/native text-generation requirements. MIT stated in repository |
| [ComfyUI-Prompt-Studio](https://github.com/tngklp/ComfyUI-Prompt-Studio) | Creative brief + optional media references -> editable prompt for selected image/video/audio target; local or API LLMs; media preparation | Multi-target prompt authoring and reference-media preparation | ComfyUI extension/workspace, not a complete film planner or video renderer. MIT stated in repository |
| [ComfyUI-MultiModal-Prompt-Nodes](https://github.com/kantan-kanto/ComfyUI-MultiModal-Prompt-Nodes) | VLM prompt generation, multi-image input, separate Wan T2V/I2V prompt flows, local GGUF and API choices | Task-specific vision prompt policies and multi-reference input | Focused on specific image/video model families; inspect supported model versions and license before importing |
| [StoryMind](https://github.com/LinHao-city/StoryMind) | Script -> structured shot list; camera scale/movement, lighting, character anchors; PromptEnhancer; cross-shot consistency tracker; multiple production pipelines | Storyboard director and persistent character/style anchors | Full-stack production system; AGPL-3.0 stated in repository, which may affect code reuse strategy |
| [Open-Magiviz](https://github.com/ItusiAI/Open-Magiviz) | Story details generated as structured JSON; character/scene/storyboard/video stages; model-specific duration rules; generation task tracking | Explicit staged production graph and model-duration constraints | More end-to-end application than reusable prompt compiler; audit code and license before adopting |

## Highest-value patterns

### A. Canonical shot intent before natural-language rendering

Do not let an LLM directly write the final provider prompt from the screenplay. First produce a validated, provider-neutral shot representation:

- dramatic purpose and story beat
- shot duration and timed action beats
- subject identity and current state
- scene geometry, blocking and screen direction
- wardrobe, props and reference-role assignments
- framing, camera angle, lens intent and camera movement
- performance: gaze, expression, gesture, posture, micro-actions
- lighting, palette, atmosphere and visual style
- dialogue, voice, ambience and sound effects
- continuity constraints and explicit prohibitions
- creator-locked text and reference-image facts

This aligns with Slate's structured shot controls, Shotkit's shots.json, video-director's timed storyboard and StoryMind's shot decomposition.

### B. Separate prompt stages

1. **Observe:** vision model describes only visible evidence in each reference.
2. **Interpret:** director model infers intended action, performance and camera only where the creator brief leaves gaps.
3. **Resolve:** merge project bible, shot intent, references, continuity and creator locks.
4. **Compile:** provider adapter maps canonical intent to target-specific syntax, length, input modes and constraints.
5. **Validate:** schema, unsupported features, duration, missing assets, conflicting instructions and prompt length.
6. **Review:** compare generated output with the shot intent; revise only failed dimensions.

H3-VisionPromptor and ComfyUI Prompt Studio are useful for Observe/Interpret; Slate and video-director for Compile/Validate; Shotkit for Review.

### C. Preserve creator intent and provenance

Every field should record:
- origin: creator / screenplay / reference observation / project bible / model inference / imported template
- confidence and evidence reference
- locked vs editable state
- source asset id and content hash where applicable
- whether it was emitted to a particular provider prompt

The compiler must not convert a visual guess into a locked fact. It must not overwrite creator-locked fields.

### D. Provider adapters are capability-aware

Each provider adapter should expose:
- supported task modes (T2V, I2V, reference-to-video, first/last frame, multi-shot)
- duration, resolution, aspect ratio and frame-rate constraints
- reference image/video/audio limits
- prompt length and field semantics
- audio/dialogue capabilities
- supported camera controls or their prompt-only approximations
- known unsupported fields and warnings

Use sourced, dated capability records. Do not treat a model name or an example workflow as proof of current support.

## Recommended CineStage implementation

1. Extend the existing StructuredShotIntent / PromptRecipe work rather than building a second prompt system.
2. Define a versioned CanonicalShotIntent schema with provenance and creator locks.
3. Add a vision-observation interface that produces evidence-bound ReferenceObservation objects.
4. Add provider capability manifests and adapters for Seedance, Kling, Veo and LTX as first targets.
5. Add a Prompt Preview showing: source facts, inferred additions, omitted fields, provider transformations and warnings.
6. Add evaluation records: generated take -> per-dimension critique -> targeted revision. Keep original prompt and every revision immutable.
7. Reuse the same CanonicalShotIntent to compile CelStudio native animation instructions, with unsupported camera/performance features clearly flagged rather than silently approximated.

## Immediate code-audit order

1. Slate: inspect shot schema, project bible, compiler, provider limits and reference analysis.
2. Shotkit: inspect storyboard-architect, visual-prompt-forge, visual-asset-critic and shots.json schema.
3. video-director: inspect storyboard schema, model-specific renderer, capability checks and tests.
4. H3-VisionPromptor: inspect system prompt, VLM observation stage, deterministic post-processing and validation.
5. ComfyUI-Prompt-Studio / MultiModal-Prompt-Nodes: inspect target definitions, reference-media handling and task-specific system prompts.

## Explicit non-goals

- Do not copy a provider prompt verbatim and call it a universal prompt.
- Do not infer camera/lens metadata from an image unless it is explicitly labeled as an estimate.
- Do not ask the user to manually write all technical prompt details.
- Do not force all content into one long text field; keep structured fields as the source of truth.
- Do not conflate an imported workflow, a prompt template and an executable provider job.
