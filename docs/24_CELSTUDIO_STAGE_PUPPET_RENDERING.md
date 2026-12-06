# CelStudio Native Stage/Puppet Frame Rendering

CineStage now exposes a native still-frame preview endpoint without replacing
CelStudio's schema or renderer.

## Endpoint

`GET /api/v1/celstudio/projects/{project_id}/shots/{shot_id}/frame?t=1.25&width=960`

- `project_id` must be registered by trusted local bootstrap configuration.
- `shot_id` must match a shot in the native compiled schema-v2 film.
- `t` is seconds within that shot; out-of-range times are rejected.
- `width` is optional and constrained to 64–3840 pixels.
- Success returns `image/png`; responses are marked no-store.

## Rendering path

The adapter delegates compilation to `celstudio.v2.project.compile_project`,
then instantiates `celstudio.v2.stage.Stage(film, root, width=...)` and calls
`Stage.frame(shot, t, frame_index=...)`. The upstream Stage compositor owns
set layers, camera, lighting, props, actor ordering, Puppet rig rendering,
post-processing and overlays. CineStage does not reconstruct or translate
CelStudio film/puppet schemas.

The Stage/Puppet renderer is optional. Project load, validation, compilation
and save continue to work when `skia-python`/Pillow renderer dependencies are
not installed; frame requests return HTTP 503 with installation guidance.
Install the pinned CelStudio upstream runtime and its declared dependencies to
enable pixel rendering.

## Verification boundary

Unit tests use a fake project module and fake Stage class to verify delegation,
argument validation, PNG response behavior and HTTP status handling. They do
not prove that a real Skia/Pillow installation can render a production project.
A real upstream fixture render remains an integration-test/deployment check.
