# Canonical DirectorPlan → AI Prompt bridge

## Decision

`DirectorPlan` is the shared, provider-neutral shot execution contract. The
native CelStudio compiler and AI prompt compiler must consume the same validated
plan. The GPT-facing structured extraction must ultimately produce a validated
`DirectorIntent`; `compile_director_plan` turns its approved revision and
immutable AssetSnapshot into the shared `DirectorPlan`.

## This adapter

`DirectorPlanPromptCompiler` serializes declared plan fields into the existing
`PromptContext`, then delegates ordering and provider/model-specific formatting
to `PromptRecipeRegistry`. It does not call an LLM or provider.

- Blocking, performance, interactions, prop-state events and beats are preserved
  as structured JSON text, not rewritten into guessed prose.
- Camera intent and continuity/hard constraints are retained.
- Style Bible version, project style, shot style, lighting, dialogue and sound
  are explicit inputs; missing values remain absent.
- The task and input mode are explicit caller inputs. The adapter does not guess
  whether an asset means text-to-video, image-to-video or video-to-video.
- Explicit reference IDs are included as preservation guidance only when
  reference images are bound to the plan. Actual provider media binding remains
  the responsibility of the existing asset/provider adapter.
- Negative prompt content is accepted only as an explicit caller input.

## Boundary

This closes the execution-side split: both native and AI routes can consume the
same DirectorPlan. It does not claim that the simpler experimental
`StructuredShotIntent` is already losslessly convertible to DirectorIntent.
Do not silently map its free-text subject/action fields into spatial blocking,
actor identities, asset versions or camera transforms. That requires explicit
asset/actor resolution and creator approval.
