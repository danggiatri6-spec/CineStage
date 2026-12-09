from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cinestage.desktop import DesktopTokenAuthenticator, create_desktop_app


TOKEN = "local-desktop-test-token-that-is-long-enough-123"


class FakeAdapter:
    def action_catalogue(self):
        return {"verbs": {"actor": [], "prop": [], "shot": []}, "channels": {}}

    def create_episode(self, root, episode_id, title):
        return {
            "script": {"id": episode_id, "title": title, "shots": []},
            "stored_script": {"id": episode_id, "title": title},
            "revision": 1,
        }


def make_series(tmp_path: Path) -> Path:
    root = tmp_path / "series"
    root.mkdir()
    (root / "series.json").write_text('{"kind":"series","id":"local-series"}', encoding="utf-8")
    return root


def test_desktop_local_app_authenticates_and_exposes_native_catalogue(tmp_path):
    root = make_series(tmp_path)
    app = create_desktop_app(root, "local-series", TOKEN, adapter=FakeAdapter())
    client = TestClient(app)

    denied = client.get("/api/v1/celstudio/series/local-series/action-catalogue")
    assert denied.status_code == 401

    wrong = client.get(
        "/api/v1/celstudio/series/local-series/action-catalogue",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert wrong.status_code == 401

    allowed = client.get(
        "/api/v1/celstudio/series/local-series/action-catalogue",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert allowed.status_code == 200
    assert "shot" in allowed.json()["verbs"]
    assert app.state.desktop_local is True


def test_desktop_local_app_can_create_episode_with_local_write_scope(tmp_path):
    root = make_series(tmp_path)
    app = create_desktop_app(root, "local-series", TOKEN, adapter=FakeAdapter())
    client = TestClient(app)

    response = client.post(
        "/api/v1/celstudio/series/local-series/episodes",
        headers={"Authorization": f"Bearer {TOKEN}"},
        json={"episode_id": "episode-01", "title": "Local Episode"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["script"]["id"] == "episode-01"


def test_desktop_token_requires_sufficient_entropy_length():
    with pytest.raises(ValueError, match="at least 32"):
        DesktopTokenAuthenticator("short", "local-series")


def test_desktop_app_rejects_missing_series_directory(tmp_path):
    with pytest.raises(ValueError, match="Not a CelStudio Series directory"):
        create_desktop_app(tmp_path, "local-series", TOKEN, adapter=FakeAdapter())


def test_desktop_local_app_serves_built_frontend_from_same_origin(tmp_path):
    root = make_series(tmp_path)
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text('<div id="root">CineStage</div>', encoding="utf-8")
    app = create_desktop_app(
        root, "local-series", TOKEN, adapter=FakeAdapter(), frontend_dist=dist,
    )
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert 'id="root"' in response.text


def test_desktop_authenticator_rejects_non_ascii_header_without_server_error():
    from starlette.requests import Request

    authenticator = DesktopTokenAuthenticator(TOKEN, "local-series")
    request = Request({
        "type": "http", "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": "/", "raw_path": b"/", "query_string": b"",
        "headers": [(b"authorization", b"Bearer " + bytes([255]))],
        "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8000),
    })
    assert authenticator.authenticate(request) is None


def test_desktop_bootstrap_config_exposes_series_id_but_not_local_paths_or_token(tmp_path):
    root = make_series(tmp_path)
    app = create_desktop_app(root, "local-series", TOKEN, adapter=FakeAdapter())
    response = TestClient(app).get("/api/v1/desktop/config")
    assert response.status_code == 200
    assert response.json() == {"series_id": "local-series"}
    assert str(root) not in response.text
    assert TOKEN not in response.text
