# 06 · Keyframe Engine

## Product contract
Keyframe generation is an independent first-class workflow. Users can create, edit, compare, approve, lock and version still images without generating video.

## Inputs
Scene/location version; character/wardrobe versions; prop versions; shot direction; camera/framing; style references; optional prior frames; user prompt and exclusions; provider/model settings.

## Prompt construction
Build a deterministic prompt package from structured shot intent and selected assets. Keep system-generated constraints, user-authored text and provider-specific formatting separately inspectable. Avoid hidden prompt mutation.

## Generation modes
- Asset/reference image creation.
- Single cinematic frame.
- Multi-frame contact sheet or shot coverage proposals.
- Variations from an approved frame.
- Inpainting/outpainting or edit-based revision where provider supports it.

## Keyframe set
For a shot, allow any number of frames with timecode/normalized time, purpose (establishing/action/pose/insert/transition), status and predecessor/successor relationships. Nine frames for a six-second shot may be a starting preset, not a mandatory rule.

## Review
Side-by-side comparison, zoom, metadata, notes, approve/reject, lock and branch variation. Approval must pin the exact artifact and asset versions.

## Quality checks
Identity, wardrobe, composition, screen direction, hand/prop plausibility, lighting, environment, text/artifact defects and match to director intent. Automated scores are advisory; human approval remains available.

## Provider interface
Capabilities must declare supported dimensions, aspect ratios, reference-image count, edit modes, seed control, output formats, safety constraints and cost-estimation reliability. Do not assume all providers support the same controls.
