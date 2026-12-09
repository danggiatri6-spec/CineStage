# CineStage MVP delivery path

## Goal

Ship a usable local-first PC MVP before implementing cloud infrastructure. The first release is successful when a creator can enter a structured screenplay, review deterministic shot coverage, bind real CelStudio characters/sets, import an approved sequence into an Episode, edit native actions/audio, and export a playable MP4.

## MVP slice (must work end to end)

1. Start the Director API and verify `GET /health`.
2. Submit structured screenplay data to `POST /api/v1/director/plan-screenplay-coverage`.
3. Review shot IDs, framing proposals, and frame-accurate durations. Plans remain `review_required`.
4. Bind each participant to an existing CelStudio actor and set to an existing CelStudio set. Never fabricate character or reference assets.
5. Approve an explicit list of shot IDs and import the sequence into a registered Series/Episode using `POST /api/v1/celstudio/series/{series_id}/episodes/{episode_id}/director-sequence-import`.
6. Load the Episode in the Studio, preview and edit native actions, add audio, and export MP4.
7. Re-open the exported MP4 with ffprobe and verify video stream, audio stream when an audio track was supplied, duration, dimensions, and frame rate.

## Explicitly out of scope for the first PC MVP

- Cloud object storage, distributed workers, multi-tenant accounts, and autoscaling.
- Multiple video-generation providers and a generalized provider marketplace.
- Fully autonomous screenplay interpretation. The deterministic planner accepts structured screenplay JSON; natural-language interpretation is a separate optional model integration.
- Full 3D, motion capture, advanced physics, and professional NLE parity.
- Automatic approval or silent replacement of an existing Episode.

## Product constraints

- CelStudio remains the native authoring and rendering engine.
- Native animation and MP4 export must work without any AI credentials or network inference.
- PC/local is the first deployment target; cloud execution remains an adapter-compatible future deployment.
- AI live-action generation is a second-stage feature and must use a real provider contract and declared model capabilities.
- Preserve project revisions, explicit asset bindings, review gates, and export provenance.

## Current integration gaps to close before calling this MVP

- The browser UI needs to submit screenplay data to the coverage endpoint and display reviewable shot results.
- The UI needs a safe, explicit shot approval and Director Sequence import flow.
- The app startup must register a trusted local Series/Episode workspace and configure the required local authentication principal.
- A clean-machine Windows setup and end-to-end acceptance run are still required.
- The API currently plans structured screenplay input; it does not itself interpret arbitrary prose.

## Release gate

Do not label the MVP complete until one clean-machine acceptance run passes the full seven-step flow above and the resulting MP4 is independently inspected. CI unit tests and isolated renderer smoke tests are necessary but not sufficient.
