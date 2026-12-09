from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException

from cinestage.director.api import configure_local_desktop_runtime
from cinestage.execution.local_auth import LocalDesktopBearerAuthenticator
from cinestage.execution.principal import require_execution_principal


TOKEN = "a" * 40


def request(host="127.0.0.1", authorization=f"Bearer {TOKEN}"):
    return SimpleNamespace(
        client=SimpleNamespace(host=host),
        headers={"authorization": authorization},
    )


def test_local_auth_accepts_valid_token_only_from_loopback():
    authenticator = LocalDesktopBearerAuthenticator(token=TOKEN, project_id="series-a")
    principal = authenticator.authenticate(request())
    assert principal is not None
    assert principal.project_id == "series-a"\n    assert {"assets:read", "assets:write", "assets:review"}.issubset(principal.scopes)
    assert principal.scopes == {"scripts:read", "scripts:write"}


@pytest.mark.parametrize("authorization", ["", "Basic " + TOKEN, "Bearer wrong", "Bearer "])
def test_local_auth_rejects_missing_or_invalid_bearer(authorization):
    authenticator = LocalDesktopBearerAuthenticator(token=TOKEN, project_id="series-a")
    assert authenticator.authenticate(request(authorization=authorization)) is None


def test_local_auth_rejects_non_loopback_and_invalid_peer_addresses():
    authenticator = LocalDesktopBearerAuthenticator(token=TOKEN, project_id="series-a")
    assert authenticator.authenticate(request(host="192.0.2.10")) is None
    assert authenticator.authenticate(request(host="not-an-ip")) is None


def test_local_auth_rejects_short_tokens():
    with pytest.raises(ValueError, match="at least 32"):
        LocalDesktopBearerAuthenticator(token="short", project_id="series-a")


def test_local_desktop_configuration_is_opt_in_and_fails_closed(tmp_path):
    app = FastAPI()
    assert configure_local_desktop_runtime(app, environ={}) is False
    with pytest.raises(RuntimeError, match="requires"):
        configure_local_desktop_runtime(app, environ={
            "CINESTAGE_LOCAL_SERIES_ID": "series-a",
        })


def test_local_desktop_configuration_registers_trusted_series_and_auth(tmp_path):
    (tmp_path / "series.json").write_text("{}", encoding="utf-8")
    app = FastAPI()
    adapter = object()
    enabled = configure_local_desktop_runtime(app, adapter=adapter, environ={
        "CINESTAGE_LOCAL_SERIES_ID": "series-a",
        "CINESTAGE_LOCAL_SERIES_ROOT": str(tmp_path),
        "CINESTAGE_LOCAL_ACCESS_TOKEN": TOKEN,
    })
    assert enabled is True
    assert app.state.celstudio_adapter is adapter
    assert app.state.celstudio_workspace_provider.resolve_series("series-a") == tmp_path.resolve()
    assert app.state.asset_bible_repository is not None
    assert app.state.asset_media_service is not None
    assert app.state.celstudio_asset_manifest_repository is not None
    principal = require_execution_principal(SimpleNamespace(
        app=app, client=SimpleNamespace(host="127.0.0.1"),
        headers={"authorization": f"Bearer {TOKEN}"},
    ))
    assert principal.project_id == "series-a"
    assert {"assets:read", "assets:write", "assets:review"}.issubset(principal.scopes)
