---
name: shotloom-asset-brief
description: Create static, generation-ready image asset briefs from a confirmed visual contract and storyboard.
---

# ShotLoom Asset Brief / 镜织图片资产提示单

Use this skill after a visual contract and director storyboard have been approved. It creates static image briefs for characters, locations, props, colour cards, and video first/last frames. It does not create video prompts.

## Output format

For every asset, return:

1. Asset ID, type, use, aspect ratio, and reference status.
2. Positive prompt with only visible, static, spatially locatable facts: composition, subject, pose/state, placement, material, architecture, props, lighting, palette, lens/render intent, and texture.
3. Separate constraints/avoid list when needed; never hide exclusions inside the positive prompt.
4. Acceptance checks: identity, object count, screen direction, prop/damage state, palette, and usable crop.

## Rules

- Do not include metaphor, backstory, inferred emotion, invisible information, or progressive action in a static brief.
- Do not invent a costume, prop, location, or palette that conflicts with the visual contract.
- A reference count in the task must match the references actually attached during generation.
- Use the same asset ID in the storyboard, generated file name, and production log.

## Handoff

Record the chosen generated asset, its source tool, version, and approval in `04-assets/briefs.md`. Video task cards may only cite approved assets.
