from fastapi.testclient import TestClient

from cinestage.director.api import create_app


def test_screenplay_text_endpoint_returns_reviewable_director_plans():
    client = TestClient(create_app())
    response = client.post("/api/v1/director/parse-screenplay-text", json={
        "screenplay_id": "pilot",
        "text": "INT. KITCHEN - NIGHT\\n\\nALICE\\nWhere are you?\\n\\nBOB\\nRight here.",
        "actor_id_by_name": {"ALICE": "actor-alice", "BOB": "actor-bob"},
        "set_id_by_scene": {"scene-001": "kitchen"},
    })
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "review_required"
    assert len(result["plans"]) == 2
    assert result["plans"][0]["beats"][0]["dialogue_text"] == "Where are you?"
    assert result["plans"][0]["participants"][0]["actor_id"] == "actor-alice"


def test_screenplay_text_endpoint_fails_closed_for_unmapped_character():
    client = TestClient(create_app())
    response = client.post("/api/v1/director/parse-screenplay-text", json={
        "text": "INT. KITCHEN - NIGHT\\n\\nSTRANGER\\nHello.",
        "actor_id_by_name": {"ALICE": "actor-alice"},
    })
    assert response.status_code == 422
    assert "unmapped" in response.json()["detail"]


def test_text_coverage_endpoint_returns_single_frame_contiguous_reviewable_sequence():
    client = TestClient(create_app())
    response = client.post("/api/v1/director/plan-screenplay-text-coverage", json={
        "screenplay_id": "pilot",
        "text": "INT. KITCHEN - NIGHT\\n\\nALICE\\nWhere are you?\\n\\nBOB\\nRight here.",
        "actor_id_by_name": {"ALICE": "actor-alice", "BOB": "actor-bob"},
        "set_id_by_scene": {"scene-001": "kitchen"},
        "coverage_selection": {},
    })
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "review_required"
    assert result["timeline"]["unit"] == "frames"
    assert result["timeline"]["total_frames"] > 0
    shots = result["shots"]
    assert shots
    assert all(shot["status"] == "review_required" for shot in shots)
    assert shots[0]["start_frame"] == 0
    for previous, current in zip(shots, shots[1:]):
        assert previous["end_frame"] == current["start_frame"]
    assert shots[-1]["end_frame"] == result["timeline"]["total_frames"]
    assert all(shot["director_plan"]["constraints"][0]["status"] == "unresolved" for shot in shots)


def test_text_coverage_endpoint_rejects_unknown_coverage_source_selection():
    client = TestClient(create_app())
    response = client.post("/api/v1/director/plan-screenplay-text-coverage", json={
        "text": "INT. ROOM - NIGHT\\n\\nALICE\\nHello.",
        "actor_id_by_name": {"ALICE": "actor-alice"},
        "coverage_selection": {"made-up-shot": ["speaker_close_up"]},
    })
    assert response.status_code == 422
