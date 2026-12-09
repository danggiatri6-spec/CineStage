# Native Phoneme-to-Viseme Performance Pipeline

CineStage's canonical PerformanceTrack stores phoneme intervals on the audio sample
clock and viseme keyframes on the video frame clock. The native CelStudio adapter
projects the resulting three mouth channels (`mouth_open`, `mouth_w`,
`mouth_round`) onto the existing Puppet rig.

## Alignment contract

- A phoneme event carries an explicit viseme class supplied by an aligner or
  reviewed dialogue annotation. CineStage does not infer a mouth shape from an
  arbitrary phoneme string.
- Sample boundaries are converted through the track's rational FPS clock.
- Silence gaps receive a neutral mouth key; adjacent events transition directly.
- Unknown viseme labels and events extending beyond the shot are rejected.
- The CelStudio adapter preserves the exact rational frame timestamp and checks
  for collisions at CelStudio's four-decimal key-time precision.

## Supported initial viseme classes

`SIL`, `REST`, `MBP`, `FV`, `TH`, `DD`, `KG`, `CH`, `SS`,
`NN`, `RR`, `AA`, `AE`, `AH`, `EH`, `IY`, `IH`, `OW`,
`OH`, `UW`, and `UH`.

These are initial three-parameter mouth presets, not a claim of complete
phonetic facial animation. The track remains renderer-neutral; future rigs may
map the same viseme labels to richer jaw, lip, tongue, cheek and facial controls.

## Responsibility boundary

This conversion does not synthesize speech, run speech recognition, or perform
forced alignment. Those steps must produce sample-accurate phoneme events and
explicit viseme labels. CelStudio remains capable of rendering without any AI
service; AI speech and alignment are optional inputs to the native animation.
