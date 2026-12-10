# ComfyUI Typed Workflow Metadata Extraction

CineStage imports ComfyUI graphs as inert JSON. Import and inspection do not load custom nodes, download weights, execute graphs, contact providers, or spend credits.

## Extracted metadata

- **Node classes:** all node class/type names, with unresolved classes reported unless the caller supplies a known-node registry.
- **Model dependencies:** checkpoint, LoRA, VAE, ControlNet, CLIP and UNet names found in explicit graph inputs or named UI widget values. A discovered name is a candidate dependency, not proof that the file exists locally.
- **Prompt fields:** text found on recognized text-encoder nodes, named provider prompt widgets (for example `model.prompt`), and sufficiently long positional text widgets on recognized video/reference nodes.
- **Provenance:** every prompt field retains node id, node class and input/widget name. Polarity is only assigned when explicit positive/negative cues exist; otherwise it remains `unknown`.
- **Source integrity:** original graph is preserved and SHA-256 is calculated over the imported JSON text.

## Conservative interpretation rules

1. Never infer positive/negative polarity from prose tone or content.
2. Never interpret arbitrary Markdown notes as generation prompts.
3. Never treat a provider model selector (for example `kling-4.0`) as a local checkpoint.
4. Positional widget fields remain explicitly indexed because their meaning depends on node version and widget schema.
5. Unknown custom nodes remain unresolved; no attempt is made to import or execute them.
6. Dependency extraction does not establish that a workflow is executable. Runtime compatibility, credentials, model availability, provider quota and node versions require separate preflight checks.

## Current coverage and remaining work

The regression fixtures cover official Kling 4 I2V, LTX 2.5 I2V, and Seedance blockout-to-video UI graphs. Named widget extraction is covered for Kling prompt text and checkpoint dependencies; positional prompt extraction is covered for LTX.

Next steps:
- Add typed external asset inputs for LoadImage, LoadVideo and audio loader nodes, including reference roles inferred only from explicit node labels/titles.
- Parse provider-specific duration, resolution, frame-rate and seed controls without hardcoding positional indices across versions.
- Add node-version fingerprints and a local dependency preflight report.
- Validate mappings against CelStudio's actual Stage/Camera DSL before translating camera controls into native animation.
