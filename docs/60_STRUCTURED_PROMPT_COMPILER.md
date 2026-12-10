# Structured Prompt Compiler

## Goal

Creators provide screenplay intent, storyboard panels, and keyframe references.
GPT converts those inputs into a versioned `StructuredShotIntent` object. CineStage
validates that object and deterministically compiles it through a model-specific
`PromptRecipe` into a provider-neutral `CompiledPrompt`. The provider adapter
then maps that compiled prompt and media references into the provider API payload.

## Pipeline

1. **Collect**: screenplay/shot brief, storyboard and keyframe asset IDs, character
   and scene asset versions, Visual Style Bible, creator constraints.
2. **Understand**: vision model extracts visible facts, composition, lighting,
   palette, subject positions, and uncertainty from each exact reference image.
3. **Structure**: GPT emits the strict `StructuredShotIntent` schema. Unknown
   details remain unresolved; they are not guessed. Every reference is identified
   by asset ID and the upstream observation record retains the content hash.
4. **Validate**: Pydantic validates shot duration, beat ordering, source references,
   and required fields. Application-level validation checks that locked facts and
   creator constraints remain present and that no unsupported capability is claimed.
5. **Compile**: `StructuredPromptCompiler` converts intent to `PromptContext`;
   `PromptRecipeRegistry` selects the exact provider/model/task/input-mode recipe.
6. **Execute**: provider adapter serializes prompt, references, duration, aspect
   ratio, and supported controls. Unsupported controls must be surfaced, not silently
   dropped.
7. **Record**: append exact compiled prompt, recipe/version, style bible version,
   workflow version, reference hashes, provider/model, job ID, output hash, and
   review result to Shot Take History.

## Important prompting policy

- **Image-to-video**: the supplied image is the visual source of truth. Prompt mainly
  for subject action, environmental motion, camera movement, timing, and interactions.
  Do not redundantly redescribe all static visual content.
- **Text-to-video**: describe subject, action, environment, composition, lighting,
  and style because no image supplies those facts.
- **Reference locks**: identity, wardrobe, props, composition, and style explicitly
  locked by the creator or grounded in references must not be rewritten by GPT.
- **Uncertainty**: unknown or ambiguous details become unresolved questions, not
  invented prompt content.
- **Model-specific behavior**: prompt ordering, negative prompt support, reference
  syntax, duration limits, and camera controls live in versioned PromptRecipe and
  provider capability records, not in the canonical shot intent.
- **Prompt length**: compile only populated and relevant sections. Do not maximize
  prompt length. Start with the minimum effective instructions and add details only
  when the shot needs them.
- **Iteration**: when a generation fails, modify one or a small number of diagnosed
  dimensions and append a new take. Never overwrite the previous prompt or output.

## Evidence and experimentation

Vendor guidance is not treated as a universal prompt law. For example, Runway
recommends focusing image-to-video prompts on motion because the input image already
provides composition, subject, lighting, and style. Google Veo guidance similarly
recommends using high-quality reference images and prompting primarily for motion.
Text-to-video has a different information need. Each provider/model recipe must
record source URLs and evidence status; CineStage's own benchmark results should
eventually supersede generic assumptions for each model.

## Integration status

This PR adds the canonical schema and deterministic compiler. It does not yet call
GPT, run image understanding, submit provider jobs, or connect to the UI. The next
integration step is a structured-output LLM adapter whose response must validate
against `StructuredShotIntent`, followed by a vision adapter and end-to-end test.
