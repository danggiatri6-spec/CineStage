---
name: shotloom-storyboard
description: Convert a confirmed short-film scene script into a director-ready storyboard and continuity plan.
---

# ShotLoom Storyboard / 镜织导演分镜

Use this skill only after the scene script is materially confirmed. It converts story beats into an executable director storyboard; it does not write image prompts or generate images.

## Inputs

- Confirmed scene script.
- Duration and aspect-ratio target.
- Production limits and any confirmed references.

## Required output

Deliver a Markdown shot table with these columns:

| ID | Scene / story beat | Duration | Frame / composition | Blocking | Camera | Light / palette | Sound | Dialogue | Edit in/out | Continuity anchors | Asset dependency | AI execution risk | Approval |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

Then add a space map; character, costume, prop, time-of-day, and damage-state rules; colour/light progression; and a list of shots needing reference assets.

## Rules

- Every shot must establish, withhold, reveal, shift power, force a choice, or release pressure.
- Do not use camera movement as decoration; state what it discovers or changes.
- Make physical geography legible before relying on rapid cutting.
- Separate image description from action: the asset handoff needs static, spatially locatable facts.

## Quality gate

Check cut direction, eyelines, prop state, light, and time. Flag any shot whose comprehension depends on an unseen action or an unverified model capability.

## Handoff

List image assets and first/last-frame dependencies by stable ID. The asset skill turns only those static requirements into image briefs.
