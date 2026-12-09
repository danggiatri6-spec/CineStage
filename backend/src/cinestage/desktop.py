"""Local PC runtime entry point for the CineStage desktop MVP.

The desktop server binds only to loopback and uses a per-launch bearer token.
It registers one explicitly selected local CelStudio Series; cloud deployments
must use their own tenant-aware identity and workspace adapters.
"""
from __future__ import annotations

import hmac
import os
from pathlib import Path

from fastapi import Request
from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles

from cinestage.director.api import configure_celstudio_series, create_app
from cinestage.execution.principal import ExecutionPrincipal


class DesktopTokenAuthenticator:
    """Authenticate the local UI with a secret held by the desktop launcher."""

    def __init__(self, token: str, series_id: str):
        if not isinstance(token, str) or len(token) < 32:
            raise ValueError("CINESTAGE_DESKTOP_TOKEN must contain at least 32 characters")
        if not isinstance(series_id, str) or not series_id.strip():
            raise ValueError("series_id must not be blank")
        self._token = token
        self._series_id = series_id

    def authenticate(self, request: Request) -> ExecutionPrincipal | None:
        authorization = request.headers.get("authorization", "")
        scheme, separator, supplied = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not hmac.compare_digest(supplied.encode("utf-8"), self._token.encode("utf-8")):
            return None
        return ExecutionPrincipal(
            user_id="desktop-local-user",
            tenant_id="desktop-local",
            project_id=self._series_id,
            roles=frozenset({"owner"}),
            scopes=frozenset({"scripts:read", "scripts:write"}),
        )


def create_desktop_app(
    series_root: str | Path,
    series_id: str,
    token: str,
    *,
    adapter=None,
    frontend_dist: str | Path | None = None,
):
    """Create an authenticated local app bound to one trusted Series directory."""
    app = create_app()
    configure_celstudio_series(app, {series_id: series_root}, adapter=adapter)
    app.state.execution_authenticator = DesktopTokenAuthenticator(token, series_id)
    app.state.desktop_local = True
    app.state.desktop_series_id = series_id

    @app.get("/api/v1/desktop/config", include_in_schema=False)
    def desktop_config():
        # This reveals only the configured logical Series ID, never its filesystem path or token.
        return {"series_id": series_id}

    if frontend_dist is not None:
        frontend_path = Path(frontend_dist).expanduser().resolve()
        if not frontend_path.is_dir() or not (frontend_path / "index.html").is_file():
            raise ValueError("frontend_dist must contain a built index.html")
        # Mount last so API routes and /health retain precedence.
        app.mount("/", StaticFiles(directory=frontend_path, html=True), name="desktop-frontend")
    return app


def run() -> None:
    """Run the PC-local API; configure the Series and token through environment."""
    series_root = os.environ.get("CINESTAGE_DESKTOP_SERIES_ROOT")
    series_id = os.environ.get("CINESTAGE_DESKTOP_SERIES_ID")
    token = os.environ.get("CINESTAGE_DESKTOP_TOKEN")
    if not series_root or not series_id or not token:
        raise SystemExit(
            "Set CINESTAGE_DESKTOP_SERIES_ROOT, CINESTAGE_DESKTOP_SERIES_ID, "
            "and CINESTAGE_DESKTOP_TOKEN before launching cinestage-desktop."
        )
    try:
        port = int(os.environ.get("CINESTAGE_DESKTOP_PORT", "8000"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError as exc:
        raise SystemExit("CINESTAGE_DESKTOP_PORT must be an integer from 1 to 65535") from exc

    repository_root = Path(__file__).resolve().parents[3]
    frontend_dist = repository_root / "frontend" / "dist"
    if not (frontend_dist / "index.html").is_file():
        raise SystemExit("Build the frontend first: cd frontend && npm install && npm run build")
    app = create_desktop_app(series_root, series_id, token, frontend_dist=frontend_dist)
    import uvicorn

    # Never expose a local filesystem-backed workspace on a public interface.
    uvicorn.run(app, host="127.0.0.1", port=port, reload=False)
