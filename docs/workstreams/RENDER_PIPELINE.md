# Workstream A — Native Render and Delivery

Base: work/celstudio-runtime-rebased

## Objective
Deliver a reproducible end-to-end CelStudio-native episode render. Reuse the pinned upstream Stage/compiler and the runtime audio patches. Do not create a second animation engine.

## Scope
1. Inspect the pinned CelStudio runtime and its applied patch set for existing film/frame/video/audio APIs.
2. Add a CineStage render orchestration layer that delegates frame production to the native renderer.
3. Define deterministic frame iteration from compiled Film FPS, shot durations and dimensions; handle frame boundaries without duplicate/missing frames.
4. Add FFmpeg mux/export only where the pinned native runtime does not already provide it.
5. Add an integration fixture proving a short episode produces a playable MP4 with expected dimensions, FPS, duration and audio stream.
6. Add failure diagnostics, cancellation/progress hooks and temporary-file cleanup.

## File ownership
Own only backend/src/cinestage/editorial/**, backend/tests/test_editorial_*.py, and docs related to render/export. Do not modify celstudio/native.py, Director files, provider registry or shared workflows without coordination.

## Acceptance
- A real pinned CelStudio fixture renders more than one frame.
- Output MP4 is probeable by ffprobe and decodable.
- FPS/frame count/duration are internally consistent.
- Audio mux is tested with a generated test tone; no paid service.
- Existing CelStudio native tests remain green.
- Document exactly which operations are upstream-native and which are CineStage orchestration.

## Explicit non-goals
No new timeline editor, animation system, AI provider, or replacement for CelStudio Stage.
