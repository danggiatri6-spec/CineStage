# Template Input Contract Compiler

## Purpose

Catalog template inputs are now compiled into typed contracts before shot composition. The compiler rejects unknown input kinds and conflicting declarations that reuse an input name with incompatible semantics.

## Supported input kinds

- Media: `image`, `image_set`, `video`, `audio`.
- Structured/scalar creator inputs: `seconds`, `observable_action`, `actor_or_point`, `timed_action`, `constraints`, `enum`, `path`, `text`, `story_intent`.

An optional `asset_kind` on a media input constrains the corresponding Asset Bible binding to one of `character`, `environment`, `prop`, `wardrobe`, or `other`. It is deliberately not inferred from an input's English name.

## Fail-closed behavior

- Required media inputs must be bound to approved references on the active Asset Bible version.
- A creator text decision cannot satisfy a media input.
- Provider media URLs are resolved separately and must be HTTPS URLs without embedded credentials.
- Required non-media inputs need explicit creator decisions or other future typed adapters; arbitrary untyped values are not accepted.
- `image_set` supports multiple references only when every binding opts into multiple references.
- Conflicting declarations fail composition instead of silently merging.

## Current boundary

The compiler and Asset Bible binder are integrated into `TemplateRepository.compose_for_shot_with_assets`. This does not upload media, resolve provider URLs, call a vision model, execute ComfyUI graphs, or start video generation. The caller still supplies explicit Asset Bible bindings and already-resolved provider URIs. Composition remains review-only and never executes a template.
