# Open Prompt & Shot-Effect Reverse Engineering

## Purpose

CineStage must study real prompts and the shots they were intended to create.
The target is not to copy long prompt strings blindly. The target is to learn the
relationship between creator intent, structured shot direction, model-specific
prompt syntax, generated results, and failure corrections.

## Evidence model

Every case study keeps four independent layers:

1. **Source**: original prompt verbatim, author/project, URL, provider/model,
   settings, source generation ID, reference assets, retrieval timestamp.
2. **Intended effect**: the desired dramatic result and visible shot requirements.
   This may come from the creator's prompt, shot brief, tutorial, or interview.
   Each field must carry provenance in the eventual ingestion adapter.
3. **Observed result**: what is actually visible/audible in the corresponding
   generated clip or frame, plus failures and human review status.
4. **GPT analysis**: inferred shot structure, confidence per field, ambiguities,
   model behavior hypotheses, reusable patterns, and failure diagnosis.

Never conflate these layers. If a focal length is not stated and cannot be observed,
GPT must mark it unknown rather than invent it. A creator's desired effect is not
proof that the model achieved it. A visible result is not proof that a particular
prompt clause caused it.

## First extraction targets

### HELL GRIND

Official project is advertised as fully open with prompts, assets, and generations.
The public reverse-engineering article reports 115,446 generations, 108 scene
folders, and 41,083 prompt-bearing records in its sampled API pull (as of its
retrieval date). It identifies:

- shared technical foundation: image/cinematography, physical lens and motion blur,
  natural-light direction, palette ratio, skin detail, physical contact/gravity,
  acting micro-behavior, composition, continuity, frame rate, audio;
- shot-specific seven-part skeleton: current character state; continuation from
  prior scene; dramatic intent; geometry/blocking; dialogue and sound; six timed
  action beats; hard rules/prohibitions;
- separate reference sheets for character states, props, locations and creatures;
- recurring failure corrections: duplicate/extra people, improvised dialogue,
  duplicated furniture, unsolicited music/subtitles;
- lens choice connected to dramatic effect;
- regeneration history for difficult shots.

Sources:
- Official film/project index: https://higgsfield.ai/contests/higgsfield-global-film-festival?tab=timeline
- Official shot-by-shot fight rebuild: https://www.youtube.com/watch?v=s-eeHOkkLss
- Archive analysis: https://xiaohu.ai/en/article/higgsfield-hell-grind-opensource/

Important: aggregate statistics and section frequencies are secondary analysis of
a live archive, not immutable official counts. Recheck before using as benchmarks.

### THE THAW / LONG WAY DOWN / TAKE YOUR TIME

Extract shot direction and production logic from the official creator breakdown:
- each character, costume, prop and location has a canonical reference plate/asset;
- each reference gets one explicit job;
- gaze directions can be encoded as small angular offsets;
- emotion should be expressed as a concrete behavioral change;
- complex stunts use a spatial/camera blockout reference;
- failed takes reveal whether to fix the prompt, fix the source still, split the shot,
  or accept a local post-production repair;
- prompt versions must be linked to takes.

Source: https://higgsfield.ai/blog/eric-hsiao-the-thaw-ai-drama

### HIGGSFIELD PROMPTING GUIDE

Extract reusable, model/provider-specific techniques, not universal laws:
- describe visible outcomes rather than abstract mood adjectives;
- use concrete verbs, numbers and timing;
- define scene context, active references, location map, first-frame blocking,
  format mode, optics, camera, action timing, physics, lighting, audio and locks;
- make positive desired states primary; use negatives to prevent known failures;
- detail only high-control dimensions and avoid restating what references already show;
- validate each technique against actual generations.

Source: https://higgsfield.ai/enterprise-help-center/platform/prompting

### GABO / THE CHRONICLES OF ENOCH

Extract long-form continuity practices:
- test candidate models, then keep the selected model stable within production;
- define visual identity early;
- analyze the final frame of a clip before generating the next shot;
- separate character identity references from environment references;
- use LLMs to organize/refine prompts, not invent the story.

Source: https://higgsfield.ai/blog/el-libro-sagrado-higgsfield-case-study

## GPT analysis task

For each source prompt/result pair, GPT should:

1. Preserve and quote the raw prompt without edits.
2. Identify prompt sections and classify each clause (story, state, staging,
   action, performance, camera, optics, lighting, style, physics, audio,
   continuity, positive lock, negative constraint, provider syntax, technical setting).
3. Extract intended shot outcome as observable criteria.
4. Build a time-coded action and performance breakdown.
5. Infer camera position, movement, focal-length effect, framing and axis only when
   supported; mark uncertainty otherwise.
6. Bind references to their specific role and locked facts.
7. Compare the generated result with the intended outcome.
8. Attribute failures to prompt ambiguity, reference mismatch, model limitation,
   workflow/parameter mismatch, or editing/continuity error only as hypotheses
   unless verified by controlled reruns.
9. Convert validated patterns into reusable PromptRecipe fragments and structured
   shot-intent examples.

## Quality gates

- Raw source text is immutable.
- Every extracted fact records its evidence source and confidence.
- GPT inferences are never represented as original creator instructions.
- "Desired result" and "observed result" are separate.
- A recipe becomes experimentally verified only after controlled generation tests.
- Model-specific instructions are tagged with provider/model/task/input mode and
  evidence date; they are not universalized.
