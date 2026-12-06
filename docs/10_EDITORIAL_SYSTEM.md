# 10 · Editorial System

## Purpose
Turn generated takes and production assets into a finished film while preserving source media and editorial decisions.

## Core functions
Media bin; shot/take selects; sequence timeline; trim/split/ripple operations; transitions; speed changes; audio tracks; dialogue/ambience/music/SFX; subtitles; titles; color/look references; proxy playback; export presets.

## Data model
Sequences contain tracks and clips. Clips reference immutable source artifacts with source in/out, timeline position, transforms, effects and version. Editorial revisions are non-destructive.

## Interchange and media
Use FFmpeg for reliable media inspection/transcoding/muxing. Prefer OpenTimelineIO-compatible timeline interchange where practical. Preserve source timebase, frame rate, sample rate, channel layout and color metadata.

## Audio
Support generated and imported dialogue, voice, ambience, music and effects. Track licensing/provenance. Do not generate or distribute copyrighted voice/music imitation without authorization.

## Export
Validate missing media, offline proxies, audio clipping, frame size, aspect ratio, frame rate, duration, subtitle encoding and output destination. Produce an export report and retain the exact timeline revision used.

## Review
Allow shot-level approval before editorial lock and sequence-level approval before final export. Never delete source takes as a side effect of editing.
