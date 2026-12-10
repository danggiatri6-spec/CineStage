---
name: shotloom-execution-review
description: Review a generated short-video clip against its task card, approved assets, and neighboring shots; produce a pass/fail or targeted retry decision.
---

# ShotLoom Execution Review / 镜织执行审看

Use this skill after a creator has generated a clip, exported a candidate, or received a failure. It is a quality-control and learning loop, not a browser automation skill.

## Inputs

- Video task card and source storyboard rows.
- Approved asset IDs and the actual attached references.
- Candidate clip, screenshots, or a factual description of the returned result.
- Previous/next shot requirements and production log.

## Review order

1. **Story:** Does the shot communicate its intended information, choice, or pressure change?
2. **Continuity:** Are character identity, costume, space, prop state, direction, light, and time compatible with neighboring shots?
3. **Camera and edit:** Does the clip start and end in usable states? Is the motion stable enough to cut?
4. **Sound and duration:** Is the requested sound present/absent as specified, and is duration usable?
5. **Rights and provenance:** Are the cited assets and references actually the approved ones?

## Required output

Deliver a review row containing:

- Task ID and candidate version.
- Decision: **pass**, **revise**, or **replace**.
- Evidence-based issues, ordered by story/continuity impact.
- The smallest corrective action that can solve the issue.
- A targeted retry brief only when revision is justified.
- Production-log update: date, owner, decision, and next action.

## Rules

- Do not call a clip “bad” without locating the failure in the task card or continuity contract.
- Do not keep retrying a task without a changed failure hypothesis.
- Do not request or use account credentials, browser automation, or unapproved references.

## Handoff

Passed clips enter edit selection. Revised clips return to Video Task Cards only if the task brief itself needs change; otherwise the creator reruns the same approved card with the minimal stated correction.
