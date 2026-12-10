# ComfyUI Dependency and Prompt Extraction

## Scope

This increment extends the Template Hub's safe ComfyUI import boundary. It parses
workflow JSON as inert data and extracts reviewable metadata. It does not execute a
graph, import custom nodes, download models, resolve credentials, or claim that a
workflow is runnable.

## Extracted data

- **Node classes:** unique class/type names from API-format or UI-format exports.
- **Unresolved custom nodes:** classes absent from the caller-supplied known-node
  catalogue. An empty catalogue intentionally means every class remains unresolved.
- **Model dependencies:** named checkpoint, LoRA, VAE, ControlNet, CLIP and UNet
  inputs when the graph exposes an explicit, recognized input key or loader class.
- **Prompt fields:** text from recognized prompt-encoding nodes. Each field retains
  its source node, node class and input/widget name.
- **Prompt polarity:** positive/negative is assigned only when the node title or
  input name contains an explicit cue. Otherwise polarity is `unknown`.

## Evidence and safety rules

1. The original graph remains intact in `WorkflowTemplate.graph`.
2. Extracted names are candidate dependencies, not proof that files exist locally.
3. UI `widgets_values` are positional. Extracted text is therefore marked
   `unknown` polarity unless the source gives an explicit cue.
4. Unknown prompt polarity must not be silently converted to positive or negative.
5. No graph is executed and no arbitrary node code is loaded.
6. Execution readiness still requires a local node registry, model inventory,
   provider credentials, and a separate explicit runtime validation step.

## Next integration step

A follow-up adapter can map this metadata to CineStage's provider capability
registry and UI preflight report. It should resolve dependencies against the local
installation, expose missing items to the creator, and only then offer execution.
