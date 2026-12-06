# 04 · Animation Stage

## Role
An optional spatial planning and motion-authoring surface inspired by 2D character staging tools. It helps the director communicate blocking, timing, screen direction and camera—not dictate the final photorealistic rendering method.

## Capabilities
- 2D scene canvas with background plates, character proxies and prop proxies.
- Character placement, scale, rotation, body facing and head/gaze direction.
- Hand target and prop/contact markers.
- Timeline with action beats, holds, transitions and camera tracks.
- Optional skeletal rigs, IK and pose libraries.
- Camera framing and safe-area preview.
- Onion-skin/keyframe comparison and shot annotations.
- Export of structured motion/staging guides for AI video generation.

## Non-goals
- Requiring a fully modeled 3D world.
- Requiring Blender rendering for final frames.
- Simulating facial micro-expression or natural eye movement as the final source of truth.
- Baking debug overlays into generated references.

## Rendering layers
Keep editor overlays, identity markers and debug colors on a separate non-export layer. Export clean reference images by default. If a provider requires colored segmentation guides, generate them as a separate explicitly labeled conditioning artifact and never confuse them with final visual references.

## Interchange
Export camera, character transforms, target points, action intervals and reference-frame mappings in a versioned JSON schema. Preserve coordinate-system metadata and unit conventions. Provide a stable mapping from stage objects to asset-version IDs.

## Fallback
Every stage-authored shot must remain usable if the animation stage is unavailable: structured direction and manually entered timing are sufficient.
