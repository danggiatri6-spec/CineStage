# Native Performance Track

This track is canonical editorial data, independent of the CelStudio renderer or a video provider. It binds phoneme events to audio sample positions, viseme keyframes to picture frames, and emotion/gaze/gesture/breath/body cues to the same actor timeline.

The first implementation provides immutable typed records, validation, and rational frame-to-sample conversion. It intentionally does not fabricate phoneme recognition, speech generation, or puppet API calls. The next adapter maps the existing CelStudio face controls (`mouth_open`, `mouth_w`, `mouth_round`) to the viseme curves after validating the pinned upstream puppet API.
