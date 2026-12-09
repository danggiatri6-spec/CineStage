import pytest
import json
from copy import deepcopy
from pathlib import Path
from fastapi.testclient import TestClient
from cinestage.director.api import app

FIXTURE = json.loads((Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text())
FIXTURE["status"] = "approved"

def payload():
    return {
        "intent": deepcopy(FIXTURE),
        "asset_snapshot": {"snapshot_id": "assets-r1", "version": "1", "assets": [
            {"entity_id": "woman", "asset_id": "char-w", "version_id": "char-woman-v3", "asset_type": "character", "name": "Woman", "reference_images": ["asset://woman/front.png"]},
            {"entity_id": "man", "asset_id": "char-m", "version_id": "char-man-v2", "asset_type": "character", "name": "Man", "reference_images": ["asset://man/front.png"]},
            {"entity_id": "cup-v1", "asset_id": "prop-cup", "version_id": "cup-v1", "asset_type": "prop", "name": "Cup"},
        ]},
        "provider_capabilities": {"provider_id": "test", "model_id": "test-video", "capability_version": "1", "supported_modes": ["keyframe", "video"]},
        "compilation_request": {"mode": "video"},
    }

def test_health_endpoint():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_compile_endpoint_returns_versioned_plan():
    response = TestClient(app).post("/api/v1/director/compile", json=payload())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["routes"][0]["route"] == "video"
    assert data["routes"][0]["prompt_package"]["asset_snapshot_id"] == "assets-r1"
    assert any("Prop cup-v1 transfers" in x for x in data["plan"]["continuity_requirements"])

def test_compile_endpoint_rejects_unapproved_intent():
    data = payload()
    data["intent"]["status"] = "draft"
    assert TestClient(app).post("/api/v1/director/compile", json=data).status_code == 422

def test_compile_endpoint_reports_missing_character_asset_as_blocking():
    data = payload()
    data["asset_snapshot"]["assets"] = [a for a in data["asset_snapshot"]["assets"] if a["entity_id"] != "woman"]
    response = TestClient(app).post("/api/v1/director/compile", json=data)
    assert response.status_code == 200, response.text
    assert response.json()["compilation_blocked"] is True
    assert response.json()["requires_director_review"] is True


def test_create_app_mounts_series_routes_and_configures_trusted_series(tmp_path):
    from cinestage.director.api import create_app, configure_celstudio_series
    from cinestage.execution.principal import ExecutionPrincipal

    root = tmp_path / "series"
    root.mkdir()
    (root / "series.json").write_text('{"kind":"series","id":"demo"}', encoding="utf-8")
    class Adapter:
        def action_catalogue(self):
            return {"verbs": {"shot": [{"name": "cam"}]}, "channels": {},
                    "expressions": [], "eases": []}
    class Authenticator:
        def authenticate(self, request):
            return ExecutionPrincipal(user_id="u1", tenant_id="t1", project_id="demo",
                                      scopes=frozenset({"scripts:read"}))
    app = create_app()
    configure_celstudio_series(app, {"demo": root}, adapter=Adapter())
    app.state.execution_authenticator = Authenticator()
    response = TestClient(app).get("/api/v1/celstudio/series/demo/action-catalogue")
    assert response.status_code == 200, response.text
    assert response.json()["verbs"]["shot"][0]["name"] == "cam"
    assert app.state.celstudio_series["demo"] == root.resolve()


def test_configure_celstudio_series_rejects_non_series_directory(tmp_path):
    from cinestage.director.api import configure_celstudio_series, create_app
    app = create_app()
    with pytest.raises(ValueError, match="Not a CelStudio Series directory"):
        configure_celstudio_series(app, {"demo": tmp_path}, adapter=object())


def test_plan_screenplay_coverage_endpoint_returns_real_frame_timed_shots():
    screenplay = {
        "screenplay_id": "api-coverage",
        "scenes": [{
            "scene_id": "office", "set_id": "office", "characters": ["speaker", "listener"],
            "beats": [
                {"type": "dialogue", "speaker": "speaker", "text": "We need to talk.", "duration_seconds": 3.0},
                {"type": "action", "actor_id": "listener", "text": "The listener turns away.", "duration_seconds": 1.0},
            ],
        }],
    }
    response = TestClient(app).post(
        "/api/v1/director/plan-screenplay-coverage",
        json={"screenplay": screenplay, "fps": 24},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["timeline"]["total_frames"] == 96
    assert [shot["coverage_role"] for shot in result["shots"]] == [
        "speaker_close_up", "listener_reaction", "two_shot", "action_master"
    ]
    assert result["shots"][0]["director_plan"]["camera"]["shot_size"] == "MCU"
    assert all(shot["status"] == "review_required" for shot in result["shots"])


def test_plan_screenplay_coverage_endpoint_rejects_unfittable_selected_cuts():
    screenplay = {
        "screenplay_id": "short-beat",
        "scenes": [{
            "scene_id": "office", "characters": ["speaker", "listener"],
            "beats": [{"type": "dialogue", "speaker": "speaker", "text": "Stop.", "duration_seconds": 0.02}],
        }],
    }
    planned = TestClient(app).post(
        "/api/v1/director/plan-screenplay", json={"screenplay": screenplay, "fps": 24}
    )
    assert planned.status_code == 200
    source_id = planned.json()["plans"][0]["shot_id"]
    response = TestClient(app).post(
        "/api/v1/director/plan-screenplay-coverage",
        json={
            "screenplay": screenplay, "fps": 24,
            "coverage_selection": {source_id: ["speaker_close_up", "listener_reaction", "two_shot"]},
        },
    )
    assert response.status_code == 422


def test_parse_screenplay_text_endpoint_returns_reviewable_structure():
    response = TestClient(app).post(
        "/api/v1/director/parse-screenplay-text",
        json={
            "screenplay_id": "pilot",
            "text": "INT. KITCHEN - NIGHT\\nALICE: Where were you?\\nBOB: At home.\\n"
                    "内景：客厅 - 夜\\n张三：你去哪了？",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["parse_metadata"]["status"] == "review_required"
    assert len(data["scenes"]) == 2
    assert data["scenes"][0]["beats"][0]["type"] == "dialogue"
    assert data["scenes"][1]["beats"][0]["text"] == "你去哪了？"


def test_parse_screenplay_text_endpoint_rejects_ambiguous_unstructured_text():
    response = TestClient(app).post(
        "/api/v1/director/parse-screenplay-text",
        json={"text": "A person enters. Then they speak."},
    )
    assert response.status_code == 422


def test_parsed_text_can_feed_existing_screenplay_coverage_planner():
    client = TestClient(app)
    parsed = client.post(
        "/api/v1/director/parse-screenplay-text",
        json={"text": "內景：客廳 - 夜\\n張三：你去哪了？\\n李四：我在家。"},
    )
    assert parsed.status_code == 200, parsed.text
    planned = client.post(
        "/api/v1/director/plan-screenplay-coverage",
        json={"screenplay": parsed.json(), "fps": 24},
    )
    assert planned.status_code == 200, planned.text
    data = planned.json()
    assert data["status"] == "review_required"
    assert len(data["shots"]) >= 2
