# Local PC MVP startup

## Requirements

- Windows, macOS, or Linux with Python 3.11+, Git, FFmpeg, ffprobe, Node.js 22+, and npm on PATH.
- CineStage backend dependencies installed in the selected Python environment:
  `python -m pip install -e backend`
- An existing CelStudio Series directory containing `series.json`, or a new target folder when using `--create-series`.
- Network access for the first pinned CelStudio bootstrap. Native animation, audio mixing, and MP4 export do not require an AI provider.

## Start

From the repository root, start with an existing Series:

```powershell
python scripts/run_pc_mvp.py --series-id my-series --series-root "D:\Projects\\MySeries"
```

Or create a new native CelStudio Series on first launch (the target folder must not already exist and its name must equal the Series ID):

```powershell
python scripts/run_pc_mvp.py --series-id my-series --series-root "D:\Projects\\my-series" --create-series --series-title "My Series"
```

The launcher checks the Series root and required tools, bootstraps the exact locked CelStudio revision and CineStage patches, installs frontend dependencies on first run when needed, and starts the API and Studio together. It can create a new Series through CelStudio's native `project.create_series` API. It adds the backend and patched engine to `PYTHONPATH`, creates a one-session random bearer token, and starts the API on `127.0.0.1:8000`. The API also initializes local Asset Bible JSON storage, content-addressed reference-image storage, and versioned CelStudio asset-manifest storage under `<series-root>/.cinestage/`.

Open the Studio at `http://127.0.0.1:5173` and paste the one-time token printed by the launcher into the Access token field. Use the matching Series ID and an existing Episode ID. Keep the launcher terminal open while using the Studio.

## Security boundary

- The local desktop authenticator is opt-in. Without all three local environment variables, API authentication remains fail-closed.
- The launcher binds the API to loopback only. The local bearer authenticator also rejects non-loopback clients.
- The token is random per launch unless an explicit `CINESTAGE_LOCAL_ACCESS_TOKEN` is supplied. Explicit tokens must contain at least 32 characters.
- The local principal is restricted to the configured Series ID and the local Studio scopes: `scripts:read`, `scripts:write`, `assets:read`, `assets:write`, and `assets:review`.
- Never expose port 8000 through a public reverse proxy or bind the local API to a network interface.
- The token is a local development credential, not a production identity provider or multi-user account system.

## Manual configuration

For an existing local process, all three variables must be supplied together:

- `CINESTAGE_LOCAL_SERIES_ID`
- `CINESTAGE_LOCAL_SERIES_ROOT`
- `CINESTAGE_LOCAL_ACCESS_TOKEN` (minimum 32 characters)

A partial configuration aborts startup rather than silently enabling weaker authentication.

## Current limitations

This launcher bootstraps the pinned CelStudio engine, starts the local API and Vite-powered Director Studio together, and registers one trusted Series. Open `http://127.0.0.1:5173`; the frontend proxies API requests to the loopback-only API at `http://127.0.0.1:8000`. If frontend dependencies are absent, the launcher installs them before startup. It is not a Windows installer, background service, cloud deployment, or automatic project creator. The user can provide an existing Series or create one with `--create-series`; a new Episode can be created from the Studio connection panel. The user must still choose the workspace root and Series ID. Full clean-machine acceptance still requires a native fixture run through screenplay planning, explicit approval/import, audio, and MP4 inspection.
