---
name: shotloom-visual-contract
description: Establish a concise whole-film visual contract that prevents character, space, prop, palette, and continuity drift.
---

# ShotLoom Visual Contract / 镜织视觉契约

Use this skill after the scene script and director storyboard are approved, before asset prompts are finalized. It creates the rules that every later image and video task must obey.

## Inputs

- Approved scene script and director storyboard.
- Target aspect ratio, intended release context, and production limits.
- Confirmed reference images, locations, wardrobe, props, or colour cards.

## Method

1. Identify repeated visual anchors: protagonists, key spaces, hero props, time states, and damage/costume states.
2. State the film’s frame, lens/movement tendency, contrast, light source logic, palette, material texture, and composition bias.
3. Convert general taste words into visible, testable facts. “Melancholic” is not a rule; “cold cyan exterior spill, one warm practical per interior” is.
4. Prioritize assets by how many shots depend on them and how costly a continuity failure would be.
5. Record allowed variation separately from non-negotiable rules.

## Required output

Deliver one concise Markdown visual contract with:

1. Frame format and camera/movement rules.
2. Colour, contrast, grain, and light-source logic.
3. Character anchors: silhouette, hair, costume, age cues, and state changes.
4. Space anchors: layout, orientation, materials, time/weather, and recurring practicals.
5. Hero-prop anchors: geometry, material, damage state, and screen-side rules.
6. Continuity matrix by scene or sequence.
7. Asset priority list: required before video work / useful later / do not generate yet.

## Quality gate

Do not pass the contract forward if it relies on uncheckable mood words, conflicts with a confirmed storyboard, or leaves a repeated person/place/prop without a stable anchor. Flag any reference that cannot be redistributed or used in the intended tool.

## Handoff

The asset-brief and image-polish skills must treat this contract as the source of truth. A proposed prompt that contradicts it is a revision request, not a new creative option.
