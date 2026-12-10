# Keyframe Director and Audio-Visual Timeline

## Keyframe Director
`planKeyframes({ shot, maxKeyframes, includeShotEndpoints })` deterministically derives a keyframe plan from authored shot duration and timed beats. It includes shot endpoints, beat boundaries, stable IDs, and explicit source attribution. It never fabricates intermediate character poses or continuity facts. Missing visual states produce KF-001 review findings. Invalid, out-of-range, or overlapping beats are rejected. A configurable cap prevents unbounded keyframe growth; shot endpoints are retained.

The initial implementation is a planning layer. It does not render images, call an image model, or infer a storyboard from screenplay text.

## Audio-Visual Timeline
`normalizeAudioTimeline` normalizes dialogue, lip-sync, sound-effect, and music cues into one seconds-based shot timebase. Cues must have positive duration and remain inside the shot. Dialogue without an overlapping lip-sync cue produces AV-001 review findings. This validates synchronization metadata; it does not synthesize speech, phonemes, music, or audio.

## Integration boundary
Both modules are provider-neutral planning utilities. Native animation and video compilers can consume their outputs in a later orchestration integration. Actual generation, media inspection, and provider-specific transport remain separate work.
