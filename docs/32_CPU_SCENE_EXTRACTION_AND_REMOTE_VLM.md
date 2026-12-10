# CPU scene extraction and remote VLM review boundary

## Local CPU stage

Install the optional CPU video extra (no model weights, CUDA or local inference):

```bash
pip install -e 'backend[video]'
```

`cinestage.execution.scene_detection.detect_scenes_and_contact_sheet` uses
PySceneDetect's ContentDetector and OpenCV decoding to produce representative
first/middle/last frames per detected scene and a JPEG contact sheet. It is a
bounded preprocessing task, not a real-time guarantee. Run it in a CPU worker
with input duration, file-size, max-scene and concurrency limits. For cloud
deployments, the same worker contract can execute on CPU instances.

## Remote VLM stage

The contact sheet is an artifact, not a local model input. Upload it to the
project-scoped media store and pass its authenticated/signed URI to a separately
configured remote VLM client. The VLM adapter must return structured findings
for character identity, scene/location, wardrobe, props, visual style and
temporal continuity. The result must retain model/provider, prompt version,
asset snapshot, shot IDs, confidence and review timestamp. VLM output is
advisory: never silently rewrite approved Asset Bible references or mark a take
approved without a human review policy.

## Deliberate exclusions

- No local VLM, face-recognition weights, InsightFace or VBench model inference.
- PySceneDetect detects visual cuts; it does not identify people or judge
  continuity.
- FFmpeg finishing/transcoding is a separate CPU worker workload and must be
  concurrency- and resource-limited.
- This module does not upload files, call a VLM, or bypass project authorization.
