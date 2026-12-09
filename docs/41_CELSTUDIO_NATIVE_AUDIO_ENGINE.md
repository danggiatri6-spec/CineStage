# 41 · CelStudio Native Audio Engine

**Status:** Architecture decision / phased implementation in progress  
**Foundation:** Pinned CelStudio runtime `scorpile/CartoonAI@ebda4deae5753768e5b42136981799b6fcdbf466`  
**Product rule:** CelStudio must remain capable of producing a complete animation film without any AI service.

## 1. Product decision

CelStudio's deterministic animation pipeline remains the primary picture-production engine:

`script.json → native compile → Stage/Puppet/Animation render → image sequence/video`

The audio system extends this pipeline. It does not replace the renderer and does not make AI a runtime dependency.

## 1.1 Implemented native foundation (current branch)

The first native implementation slices are being maintained as ordered patches against the pinned upstream source:
- `celstudio/v2/audio.py`: deterministic PCM16 WAV timeline mixdown, rational frame-to-sample conversion (nearest sample, exact ties round up), clip/track gain, pan, mute, fades and saturating output.
- `celstudio/v2/audio_project.py`: versioned `audio.json` persistence, independent optimistic revision counter, previous-version backup, project-relative media references and path-traversal/symlink escape checks.
- CineStage-owned regression tests exercise the native modules when the pinned CelStudio runtime is present; backend-only test runs skip these optional runtime tests.
- CelStudio's full-film render path now detects a saved `audio.json`, renders picture to a temporary silent MP4, mixes the native timeline to WAV and muxes AAC audio with FFmpeg while stream-copying the video. Single-shot renders remain silent by design because their local frame origin is not yet mapped to the full-project audio clock.
- CineStage's authenticated Series/Episode API now exposes GET/PUT audio-project endpoints, backed by the same native CelStudio `audio.json` store and its independent revision guard.
- The Series/Episode API also accepts bounded raw-body media uploads (100 MiB maximum) and normalizes supported FFmpeg-readable audio into project-owned 48 kHz stereo PCM16 WAV assets. The native import utility rejects path traversal and overwrite of an existing destination.
- The native audio-project module exposes bounded, channel-separated PCM16 waveform peak extraction (up to 4,096 buckets) for project-owned Episode media; the authenticated Series/Episode API serves this data for editor waveform rendering without exposing filesystem paths outside the Episode workspace.

This is a working first vertical slice, not completion of P0. Current limits: PCM16 WAV only, source sample rate must already match the project rate, mono/stereo only, no resampler/prober, no waveform cache, no bus/automation system, and no media-import UI or loudness/export validation report yet.

The first audio milestone is not "AI voice generation". It is a deterministic, editable, frame-aligned native audio timeline that can use:
- user-recorded/imported audio;
- generated audio from optional AI providers;
- library sound effects and music;
- silence and manually authored timing.

AI is an optional content source and assistant. The timeline, synchronization, mixing, muxing and export remain deterministic local production functions.

## 2. Source-of-truth and timing

### 2.1 One canonical picture timebase

Use the CelStudio film's declared frame rate as the picture timing authority. Represent frame rate as a rational pair `fps_num/fps_den`, never as a floating-point FPS value.

All shot/scene boundaries and audio event anchors are integer frame positions on the project timeline. Convert to seconds only at API and UI boundaries.

For an event anchored at frame `f`, its exact nominal time is:

`t = f × fps_den / fps_num`

Do not accumulate floating-point frame durations.

### 2.2 Audio sample clock

Audio media has its own integer sample clock. Store:
- sample rate (for example 48,000 Hz);
- channel count and channel layout;
- sample count;
- source in/out sample positions;
- timeline anchor frame;
- optional sub-frame offset expressed as a rational time or integer project audio ticks.

The renderer/muxer must perform an explicit rational conversion between the picture frame clock and audio sample clock. Never assume that every video frame maps to an integer number of audio samples.

For frame `f`, the corresponding ideal sample position is:

`sample = round(f × fps_den × sample_rate / fps_num)`

Keep the original rational mapping and apply a documented rounding policy (nearest sample, with deterministic tie-breaking). Avoid repeated frame-to-sample-to-frame conversions.

### 2.3 Event duration is not the same as clip placement

An audio event has a desired semantic interval and a realized media duration:
- `start_frame` / `end_frame`: intended synchronization window;
- `source_in_sample` / `source_out_sample`: selected source range;
- `timeline_start_frame` (or a more precise project audio tick): placement;
- `actual_sample_count`: measured media duration.

For dialogue, the intended window is a performance constraint, not permission to stretch speech arbitrarily. If generated speech does not fit, use controlled regeneration, alternate delivery, approved time adjustment, or an explicit editorial exception. Do not silently time-stretch until it sounds unnatural.

## 3. Native audio domain model

Add a versioned audio document/extension associated with the native CelStudio project. Preserve unknown script fields and upstream compatibility. Do not fork or rewrite the upstream script schema merely to add audio.

Suggested logical entities:

### AudioProject
- schema version;
- project ID and revision;
- canonical rational frame rate;
- target audio sample rate and channel layout;
- ordered tracks;
- audio asset references;
- mix/export settings.

### AudioTrack
- stable ID and name;
- type: `dialogue`, `voice_over`, `sfx`, `ambience`, `music`, or `master_automation`;
- channel/role metadata;
- gain, mute, solo and optional bus routing;
- ordered clips.

### AudioClip
- stable ID;
- immutable media asset reference and content hash;
- track ID;
- timeline placement;
- source in/out sample positions;
- gain/pan;
- fades and automation;
- optional scene/shot/character/action-event links;
- provenance: imported, recorded, library, generated;
- generation provider/model/job metadata when applicable.

### AudioCue
A semantic event that may or may not yet have media:
- cue type: dialogue, footsteps, impact, ambience, music cue, etc.;
- actor/character and voice identity where applicable;
- text or sound description;
- emotional/performance direction;
- intended start/end frames;
- linked shot/action/prop event;
- status: planned, generated, selected, needs-review, approved.

Cues are creative intent; clips are realized media. A cue can have multiple candidate takes, while the timeline selects one immutable clip.

## 4. Audio generation contract

The AI Audio Director consumes structured cues and context, not an unstructured MP4 alone.

Inputs may include:
- script dialogue and speaker IDs;
- scene/shot/action timing;
- character voice profile and approved voice identity;
- emotion, delivery, pace, pronunciation and language;
- action/prop events for sound effects;
- scene mood and music direction;
- target interval and tolerance;
- reference media when the provider supports it.

Outputs must normalize to:
- audio artifact URI and content hash;
- sample rate, channels, codec and exact sample count;
- text/audio alignment or word/phoneme timestamps when available;
- provider/model/job/provenance;
- duration-fit result and any unsupported constraints;
- cost and authorization receipt where generation is paid.

Provider capabilities must be declared. Do not assume every TTS provider returns word alignment, supports voice consistency, accepts timing constraints, or can synthesize effects/music. A provider lacking alignment metadata can still return audio, but the system must mark alignment as unavailable and use local measurement plus review.

### Dialogue fitting policy

1. Reserve the intended dialogue interval from the canonical script/timeline.
2. Generate a performance using the target duration, pace and delivery guidance when supported.
3. Measure actual sample count and inspect alignment metadata.
4. If outside the allowed tolerance, attempt a bounded re-generation or alternate delivery.
5. Apply only small, quality-checked time adjustment if explicitly allowed.
6. If it still does not fit, create a review finding; do not shift adjacent animation or other dialogue automatically.
7. Persist the chosen take and its exact timing as an immutable artifact/clip.

## 5. Deterministic audio engine

The native engine must work with AI disabled and provide:
- import and media probing;
- waveform/peaks generation;
- clip placement, trim, split, slip and move;
- track gain, clip gain, pan and mute/solo;
- fades and keyframe automation;
- dialogue/music/SFX/ambience buses;
- loudness and peak analysis;
- deterministic offline mix;
- final audio/video mux;
- export validation and report.

Use FFmpeg (or another explicitly selected deterministic media backend) for probing, resampling, mixing and muxing. Keep the edit decision model independent from FFmpeg command construction. Preserve source media; edits are non-destructive.

A no-AI acceptance project must be able to import recorded dialogue, music and effects, place them against CelStudio frames, mix them and export a playable MP4.

## 6. Lip-sync integration

Lip sync is a downstream optional adapter, not a prerequisite for audio export.

Preferred input order:
1. provider-supplied word/phoneme timestamps;
2. local forced alignment against the final selected dialogue take;
3. manual cue/viseme editing.

Map aligned phonemes/visemes into the actual mouth/expression channels supported by the pinned CelStudio Puppet rig. Rig capability must be inspected per character. Never assume every puppet has the same mouth shapes.

Generate native face-channel keyframes on the same project timebase. Keep the original acting animation intact and compose mouth channels without overwriting unrelated face/body channels. If the rig lacks a required viseme, report the limitation and use the closest supported mouth pose or manual review.

## 7. Editorial and render integration

The audio timeline is part of the canonical editorial sequence, but the native CelStudio picture timeline remains authoritative for animation timing.

Export pipeline:
1. compile and render CelStudio picture output;
2. render/mix the selected audio timeline to a master audio artifact;
3. probe picture and audio streams;
4. verify frame rate, frame count, sample rate, channel layout, start offset and end duration;
5. mux without changing picture timing;
6. inspect clipping, silence gaps and A/V offset;
7. produce export report and retain the exact script, audio timeline, assets and render revisions.

The muxer must not silently alter picture frame rate or drop/duplicate frames to make audio fit. If durations differ, report the discrepancy and apply an explicit policy.

## 8. User workflow

The director should be able to:
- generate or edit the CelStudio animation first;
- open Audio Studio from the same project;
- review automatically proposed dialogue/SFX/music cues;
- generate audio selectively or import recordings;
- audition multiple takes and choose one;
- see waveforms aligned to animation frames;
- edit timing and fades manually;
- regenerate one cue without regenerating the film;
- preview synchronized picture and sound;
- export a final film with or without AI.

The user must always be able to bypass AI generation and manually complete the audio edit.

## 9. Implementation sequence and acceptance gates

### P0 — Timing and data contract
- Define versioned audio project/track/clip/cue schemas.
- Implement rational frame-rate and sample-position conversion helpers.
- Validate bounds, IDs, track types, clip source ranges and timeline ordering.
- Add migration/unknown-field preservation tests.

Acceptance: identical inputs always produce identical frame/sample placement; fractional frame rates such as 30000/1001 are covered.

### P0 — Native audio assembly without AI
- Probe/import common audio formats.
- Persist non-destructive audio timeline revisions.
- Render deterministic mix and mux with CelStudio output.
- Add export validation and report.

Acceptance: an offline fixture with imported dialogue, music and SFX produces a playable MP4 with verified duration and bounded A/V offset, without network credentials or AI providers.

### P1 — AI Audio Director
- Convert script dialogue/action/mood into reviewable AudioCues.
- Add provider capability declarations and normalized audio artifact results.
- Integrate authorization, cost, idempotency, retry and provenance.
- Keep AI generation optional per cue.

Acceptance: mock-provider contract tests cover successful generation, timeout, invalid media, missing alignment metadata, retry and cancellation; tests never make paid API calls.

### P1 — Dialogue timing and lip sync
- Duration-fit workflow and review findings.
- Word/phoneme alignment adapter.
- Per-rig viseme mapping and native face-channel keyframe composition.

Acceptance: selected dialogue take remains synchronized after edit/re-render; unsupported mouth shapes are reported rather than guessed.

### P2 — Music and sound design assistance
- Scene/shot-level music cue planning.
- Action-derived SFX cue proposals.
- Ambience continuity and mix automation suggestions.

Acceptance: regeneration of one cue does not change other selected clips or the picture render.

## 10. Explicit non-goals

- Making AI mandatory for any audio or video export.
- Allowing an AI provider to change CelStudio picture timing.
- Treating generated audio duration as automatically correct.
- Replacing the native animation renderer with a video model.
- Assuming a provider's TTS, music, sound-effect or alignment capabilities without a tested declaration.
- Overwriting original media or upstream CelStudio project data.

## 11. Architectural invariant

**CelStudio authors and renders the animation. The native audio engine synchronizes and mixes sound against its canonical timeline. AI may propose and generate audio assets, but never owns the timeline clock or becomes a prerequisite for film export.**

- Native timeline edits now use stable track/clip IDs and revision-checked PATCH operations for track creation/removal, track gain/mute, clip insertion/removal, move, trim, split, gain, pan, and fade envelopes. Each accepted edit is validated and atomically persisted as a new audio-project revision.


## 12. Native audio editorial workspace

The Director desktop workspace exposes the same native AudioProject through a multitrack editor:
- horizontal time ruler and synchronized zoom scale;
- waveform lanes positioned from frame-clock start positions and source sample ranges;
- pointer drag commits a frame-quantized `move_clip` operation to the native project API;
- clip gain, pan, trim, split, fades, track gain and mute remain ID-addressed operations;
- undo/redo restores bounded project snapshots as new revisions, rather than rewinding revision numbers;
- history is project-local, stores at most 50 prior snapshots per direction, and is invalidated on a new edit after undo;
- stale revisions return conflict responses and do not overwrite newer edits.

The browser only supplies interaction and visualization. It does not own authoritative clip positions or persist a second timeline. Zoom changes presentation scale; clip placement remains stored in integer CelStudio frames. Dragging is committed only after pointer release, and all server-side timeline validation still applies.
