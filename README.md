# CineStage

**AI Director · AI Keyframe Studio · AI Video Studio · Film Post-production**

CineStage is an AI-native film production system. The director defines story, performance, staging, camera language and editorial intent; specialized AI engines turn that intent into images, moving performances and finished films.

> Product principle: the director decides how the film should be made; AI does the making.

## Core capabilities
- **Keyframe Studio:** create, revise, lock and version cinematic stills independently.
- **Video Studio:** generate complete shots directly from text, references or structured direction—keyframes are optional.
- **Director Stage:** plan blocking, screen direction, camera, timing, eyelines, hand targets and interactions.
- **Performance Engine:** translate direction or animation guides into believable live-action performance; AI owns facial nuance, gaze and natural detail.
- **Asset Bible:** persistent, versioned characters, locations, props, wardrobe and visual references.
- **Editorial:** review, assemble, cut, sound-design, subtitle and export.

## Three equal workflows
1. **Keyframe-first:** script → assets → shot plan → keyframes → approval → video → edit.
2. **Video-first:** script → assets → direction → video generation → continuity review → edit.
3. **Director hybrid:** direction/blocking → keyframes → optional animation guide → AI live-action video → review.

No workflow is forced through the animation stage or a 3D renderer.

## Documentation
Start with [Product Vision](docs/00_PRODUCT_VISION.md), [Product Specification](docs/01_PRODUCT_SPEC.md), [Architecture](docs/02_SYSTEM_ARCHITECTURE.md), and [Development Rules](docs/18_DEVELOPMENT_RULES.md). The docs directory is the normative product and engineering specification.

## Current status
Documentation-first project. Implementation, provider integrations, model capabilities and third-party licenses must be verified before being treated as production-ready. See [Open-source Audit](docs/17_OPEN_SOURCE_AUDIT.md).

## Non-negotiable engineering principles
- Keyframe generation and complete-video generation are independent first-class capabilities.
- Assets and their versions are immutable and reusable across scenes.
- Direction is structured data, not only prompt prose.
- Paid generation requires explicit user approval; never silently call paid APIs.
- Preserve provenance: model/provider, parameters, prompts, asset versions, outputs, cost and review status.
- Internal debug colors/overlays must never leak into final generated imagery.
- Blender/3D may assist previs, but must not be a mandatory final-image path.
- Never commit API keys, credentials, private footage or user secrets.

## License
No repository-wide license is declared yet. Do not assume the code or assets are open for reuse until a license is selected and added.
