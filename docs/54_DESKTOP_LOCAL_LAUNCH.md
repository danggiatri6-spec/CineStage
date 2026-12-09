# Desktop-local CineStage runtime

The desktop MVP runs the same FastAPI application and pinned CelStudio engine on
the user's PC. It does not require an AI provider for native animation editing,
rendering, or MP4 export.

## Launch configuration

Install the backend and provision the pinned CelStudio runtime first. Then set:

- `CINESTAGE_DESKTOP_SERIES_ROOT`: absolute path to a trusted CelStudio Series
  directory containing `series.json`.
- `CINESTAGE_DESKTOP_SERIES_ID`: logical project/Series ID used by API routes.
- `CINESTAGE_DESKTOP_TOKEN`: a random secret of at least 32 characters.
- `CINESTAGE_DESKTOP_PORT`: optional local port (default 8000).

Launch with `cinestage-desktop`. The launcher serves the built React UI and API from the same origin. The UI
reads the configured logical Series ID from `/api/v1/desktop/config` (the
endpoint never exposes the filesystem path or bearer token). If the Episode ID
field is left blank, the UI loads the first Episode returned by the authenticated
Series API. The connection panel can also create a new Episode through the native
Series API and open it immediately. The user still enters the local bearer token in the connection
panel. The server binds exclusively to `127.0.0.1`; it never exposes a local
filesystem workspace on a public network interface. Requests without the token
fail closed.

Example (PowerShell):

```powershell
$env:CINESTAGE_DESKTOP_SERIES_ROOT = "D:\CineStage\Projects\MySeries"
$env:CINESTAGE_DESKTOP_SERIES_ID = "my-series"
$env:CINESTAGE_DESKTOP_TOKEN = "replace-with-a-random-secret-of-at-least-32-characters"
cinestage-desktop
```

Example (macOS/Linux):

```bash
export CINESTAGE_DESKTOP_SERIES_ROOT="$HOME/CineStage/Projects/MySeries"
export CINESTAGE_DESKTOP_SERIES_ID="my-series"
export CINESTAGE_DESKTOP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
cinestage-desktop
```

## Windows quick start

From the repository root, open PowerShell and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\\scripts\\start_desktop.ps1 -SeriesRoot "D:\\CineStage\\Projects\\MySeries" -SeriesId "my-series"
```

The script creates a project-local Python virtual environment, installs the
backend, provisions the pinned CelStudio revision and CineStage patch overlay,
installs frontend dependencies, builds the production UI, generates a
per-launch bearer token, and starts the local server. It prints the token once;
copy it into the editor connection panel. Pass `-Port 8010` or `-Token` to
override the defaults.

Prerequisites: Windows PowerShell, Python 3.11+, Git, Node.js 22+ with npm, and FFmpeg available as `ffmpeg.exe` on PATH (required for native MP4 export).
The supplied Series directory must already exist and contain `series.json`.
The first launch requires network access to retrieve pinned source and package
dependencies. The native CelStudio animation/render/export path does not require
an AI provider.

This is a bootstrap launcher, not yet a signed installer or a complete native
desktop shell. Cloud deployment must use a tenant-aware authenticator and
workspace provider rather than this local token adapter.
