# AI Creative Library: Prompt recipes, creative templates, and workflow imports

## Purpose

CineStage stores creative intent independently from any one generation vendor.
A Director shot is expressed as structured scene, action, camera, lighting, style,
dialogue, sound, continuity, and reference context. A model-scoped PromptRecipe
turns that intent into a prompt package only after a provider/model/task is selected.

## Prompt recipe behavior

A recipe is scoped to a task and input mode, and may be global, provider-wide,
or model-specific. Exact provider/model recipes take precedence over broader
recipes. Equal-precedence ambiguity is rejected rather than guessed.

Negative prompt behavior is explicit per recipe:

- `separate`: preserve the negative prompt in its own output field;
- `inline`: add a clearly labeled avoidance instruction to the positive prompt;
- `unsupported`: omit it and record the omission.

The compiled record includes recipe ID/version, provider/model, evidence status,
source URLs, and omitted sections. Vendor-documented and experimentally verified
recipes require provenance. Experimental recipes are not presented as verified.

This is a provider-neutral intermediate package. A provider adapter must map
these fields to the exact vendor API contract; this module does not submit jobs.

## Workflow template import

`import_comfyui_workflow` parses ComfyUI API or UI JSON exports as inert data.
It preserves the source graph, computes a SHA-256 fingerprint, extracts node
classes, and records classes absent from the local known-node catalogue as
unresolved dependencies.

Import does not install custom nodes, download checkpoints, load Python modules,
evaluate expressions, or execute the graph. Unknown node classes are retained
for inspection rather than silently discarded. Before execution, a future
workflow runner must separately validate dependencies, model assets, input/output
ports, resource requirements, and provider compatibility.

## Current limitations

- The prompt compiler and workflow importer are library modules; they are not
  yet wired into the Director UI or provider submission pipeline.
- The ComfyUI importer preserves raw graph data and identifies node classes;
  it does not yet infer semantic input/output ports or convert arbitrary node
  graphs into executable CineStage operations.
- No public workflow is automatically installed or run.
- Prompt quality claims require repeatable tests against the named model version.
