# Shared Shot Route Compiler

## Purpose

A single approved shot can be rendered through two distinct execution routes:

- Video generation: `StructuredShotIntent` -> `StructuredPromptCompiler` -> provider/model prompt recipe.
- Native animation: `DirectorPlan` -> CelStudio `NativeAnimationCompiler` -> proposed native Script patch.

`ShotRouteCompiler` coordinates these outputs without pretending the two intermediate schemas are interchangeable. The screenplay/Director interpretation layer must produce both validated projections from the same creator-approved shot.

## Shared invariants

- `StructuredShotIntent.source_shot_id` must equal `DirectorPlan.shot_id`.
- Both plans must use the same duration.
- Every source reference ID used by the video prompt must exist in the DirectorPlan asset snapshot.
- Prompt compilation and native compilation receive the same shot-level creator decision context through their respective typed plans.
- Native compilation remains subject to the pinned CelStudio runtime catalogue and validation; no unsupported native action is invented.

## Current integration boundary

The coordinator accepts the native compiler as an injected dependency. This keeps the Template Hub branch independently testable and avoids copying the native compiler implementation across stacked pull requests. The native compiler currently lives in the separate `work/native-animation-compiler` development branch and must be merged or integrated before this coordinator can be wired into the application runtime.

This module does not call GPT, a video provider, ComfyUI, or the CelStudio runtime by itself. It only coordinates validated compilers and returns proposed outputs for review.
