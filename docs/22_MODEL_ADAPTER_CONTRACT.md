# Model Adapter Contract

## Purpose
The Model Adapter converts CineStage's canonical compiled payload into a versioned, model-oriented prompt package. It does not change the canonical shot, asset records, scene locks, or source prompt.

## Important boundary
A prompt dialect is not a provider API contract. Model names such as `ltx-2.5` and `minimax-h3` are profile identifiers used to organize prompt language and information. The adapter intentionally does not claim that its output is a directly executable HTTP request. Endpoint, authentication, parameter names, duration/resolution limits, reference-image fields, audio fields, and model availability must be verified against the provider's current official API documentation before a transport adapter is implemented.

## Input
- A `VideoCompiler` payload with `target: "video"` and `shot_id`.
- A registered model profile.
- Optional capability overrides supplied by a verified deployment integration.

## Output
- Stable package type and package version.
- Model profile ID and version.
- Prompt text plus named semantic sections.
- Timing, audio synchronization, and versioned reference assets where supported.
- Explicit review findings for unsupported features.
- `transport.ready: false` until a provider-specific transport adapter validates and maps the package.

## Safety and continuity rules
1. Never mutate the source payload.
2. Preserve shot_id and asset reference versions.
3. Never silently drop unsupported timing, audio, or reference features; report them.
4. Do not invent model capabilities or provider parameter names.
5. Keep model profile version separate from provider API version.

## Current profiles
- `ltx-2.5`: motion-explicit prompt organization.
- `minimax-h3`: cinematic narrative prompt organization.
- `generic-video`: structured semantic sections.

These are initial internal dialect profiles, not certification of current vendor API compatibility.
