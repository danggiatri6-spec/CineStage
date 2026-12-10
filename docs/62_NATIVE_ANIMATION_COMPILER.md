# Native Animation Compiler

## Purpose

Use the same structured Director Plan as the AI-video route, but compile it into
CelStudio's native 2D/2.5D Script. This improves native animation with cinematic
blocking, acting, gaze, gesture, timing and continuity knowledge extracted from
real AI-film prompts and production breakdowns.

## Current implementation

`NativeAnimationCompiler` delegates to the existing
`compile_director_to_celstudio_script` bridge. It does not create a parallel
animation DSL. Explicit actor-to-character mappings and a calibrated
`CelStudioProjection` are required. Existing project assets and shots are retained.
The compiler emits a proposed Script object and never writes or saves the project.

When the pinned native runtime is supplied, the compiler checks generated action
verbs against `NativeCelStudioAdapter.action_catalogue()` and validates the full
proposed Script through the native project checker. Without that runtime, output
is an unvalidated proposal and must not be described as render-ready.

## Shared director knowledge

The Director Plan already carries participants, 3D blocking, time-coded paths,
performance, gaze, hand targets, interactions, camera, beats, constraints and
immutable asset references. The native bridge projects supported data to CelStudio:
- root transforms and paths -> native actor placement and `to` actions;
- actor-to-actor gaze -> native `look_at`;
- mapped emotional states -> native `face`;
- calibrated hand targets and paired contact -> native IK when the runtime is present.

## Safety and fidelity rules

- Never guess character mappings, set mappings, world-to-stage scale or origin.
- Never silently approximate unresolved contact, 3D rotation, unsupported gestures,
  or unknown expressions.
- Findings remain visible for Director review.
- AI video-only plans cannot be routed to the native animation compiler.
- Compilation is pure: no project mutation, provider call, file write or job creation.

## Known limitations inherited from the bridge

This is the first native route, not a claim that every Director field is executable.
The bridge currently has limited expression vocabulary, only certain gaze targets,
and requires the native runtime for IK/contact solving. Some performance events
may not yet be translated with their full time intervals. Camera, lighting,
secondary motion, detailed finger posing, physics and native audio synchronization
need separate calibrated mappings and tests. These are the next work items.

## Next integration

1. Add explicit time-coded native acting channels (head, gaze, torso, weight shift).
2. Compile camera plans to native camera tracks using the actual CelStudio schema.
3. Add style-aware lighting/FX mappings.
4. Add native audio/viseme synchronization and validate against speech timing.
5. Add render-based regression tests comparing target blocking and rendered frames.
