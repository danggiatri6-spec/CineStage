---
name: shotloom-video-task-cards
description: Convert approved storyboards and image assets into concise, tool-agnostic video-generation task cards.
---

# ShotLoom Video Task Cards / 镜织视频任务卡

Use this skill after the director storyboard and required image assets are approved. It creates generation-sized tasks for a creator to submit to an authorized video-generation tool. It does not generate images or control a website.

## Inputs

- Approved director storyboard.
- Approved visual contract.
- Approved local image assets with stable IDs and known reference status.
- Target clip duration, target tool/model limitations, and intended edit order.

## Method

1. Split only where a shot has a self-contained start state, action/change, and end state.
2. Cite every required image asset by ID and name its role: character, space, prop, first frame, or last frame.
3. Describe motion in phases: opening state → camera/blocking change → end state / transition.
4. Preserve screen direction, wardrobe, prop state, light, and time across task boundaries.
5. Give sound and edit information enough specificity to be evaluated but do not promise tool features it cannot support.

## Required output

For each task provide:

1. Task ID and source storyboard shots.
2. Exact asset/reference calls and their role.
3. A concise video prompt: camera, blocking, action phases, transition, and sound.
4. Start/end continuity state.
5. Acceptance checks and a targeted fallback if the main action fails.

## Quality gate

Do not release a card that cites an unapproved or missing asset, mixes a static image prompt into a motion request, has no edit-out state, or asks a model to create reliable readable text. Critical text should be a controlled post-production element.

## Handoff

The creator submits each task manually in an authorized service, then gives the task card and returned clip to Execution Review. Do not automate logins, simulate browser actions, or share personal accounts.
