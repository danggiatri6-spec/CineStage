# 07 · Video Engine

## Product contract
Complete video generation is independent of keyframes and animation. A user can create a shot from text plus structured direction and asset references without first generating a still.

## Modes
- Text-to-video.
- Image/reference-to-video.
- Keyframe-conditioned or first/last-frame generation.
- Multi-reference character/location conditioning.
- Optional motion/staging guide conditioning.

## Request model
Shot intent; target duration; aspect ratio; output resolution; frame rate if supported; character/location/prop references; camera and action beats; dialogue/audio requirements; exclusions; provider/model; cost estimate; consent record.

## Capability negotiation
Before dispatch, compare requested controls with provider capabilities. Explicitly report unsupported controls and fallback behavior. Never silently drop a required reference, duration or camera constraint.

## Shot generation
Support multiple takes, bounded retries, continuation/extension where supported, and shot-level variants. Preserve each source request and output. Never overwrite an approved take.

## Continuity-aware generation
Include pinned asset versions and neighboring-shot context when useful. Neighboring shots are context, not permission to alter approved content. Provide optional first/last-frame anchors and screen-direction constraints.

## Review
Playback, frame stepping, metadata, audio inspection, compare takes, mark in/out, approve/reject, notes and continuity flags.

## Limitations
Model outputs are stochastic. Structured direction improves controllability but does not guarantee exact physical execution. Surface uncertainty and offer targeted regeneration rather than claiming deterministic control.
