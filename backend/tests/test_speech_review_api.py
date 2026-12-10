from copy import deepcopy
from pathlib import Path

from fastapi.testclient import TestClient

from cinestage.director.api import create_app
from cinestage.execution.principal import ExecutionPrincipal
from cinestage.editorial.speech_review_store import SQLiteSpeechReviewStore
from cinestage.editorial.dialogue_store import SQLiteDialogueLineStore
from cinestage.editorial.dialogue import AlignmentStatus, DialogueLine, SpeechAlignment, SpeechTake, TakeReviewStatus
from cinestage.editorial.speech_media_store import FileSystemSpeechMediaStore


class Authenticator:
    def __init__(self):
        self.scopes = frozenset()

    def authenticate(self, request):
        return ExecutionPrincipal(
            user_id="user-1", tenant_id="tenant-1", project_id="project-1",
            scopes=self.scopes,
        )


class Workspace:
    def resolve_series(self, series_id):
        return "/trusted/series"


class Adapter:
    def __init__(self):
        self.script = {
            "fps": 24,
            "shots": [{
                "id": "shot-1", "duration": 4.0,
                "actors": [{"id": "actor-1", "character": "hero"}],
                "actions": [],
            }],
        }
        self.revision = 1

    def load_episode(self, root, episode_id):
        return {"revision": self.revision, "script": deepcopy(self.script)}

    def patch_episode_timeline(self, root, episode_id, operations, *, expected_revision):
        assert expected_revision == self.revision
        updated = deepcopy(self.script)
        for operation in operations:
            shot = updated["shots"][0]
            if operation["type"] == "remove_action":
                shot["actions"].pop(operation["index"])
            else:
                shot["actions"].append(operation["action"])
        self.script = updated
        self.revision += 1
        return {"revision": self.revision}


def make_line():
    return DialogueLine(
        line_id="line-1", character_id="hero", text="你好",
        locale="zh-CN", voice_profile_id="voice-1",
        start_frame=0, end_frame=48, shot_id="shot-1",
    )


def make_take(review=TakeReviewStatus.APPROVED):
    return SpeechTake(
        take_id="take-1", line_id="line-1",
        media_uri="asset://speech/take-1.wav", content_sha256="a" * 64,
        duration_samples=48000, sample_rate=48000, channels=1,
        voice_profile_revision=1, alignment_status=AlignmentStatus.MANUAL,
        review_status=review,
        alignment=(
            SpeechAlignment(start_sample=0, end_sample=12000, label="AA",
                            phoneme="a", viseme="AA"),
        ),
    )


def configured_client(tmp_path):
    app = create_app()
    auth = Authenticator()
    adapter = Adapter()
    app.state.execution_authenticator = auth
    app.state.celstudio_adapter = adapter
    app.state.celstudio_workspace_provider = Workspace()
    app.state.speech_review_store = SQLiteSpeechReviewStore(tmp_path / "review.sqlite3")
    app.state.dialogue_line_store = SQLiteDialogueLineStore(tmp_path / "dialogue.sqlite3")
    app.state.speech_media_store = FileSystemSpeechMediaStore(tmp_path / "speech-media")
    return TestClient(app), auth, adapter


def upload_take_media(client, take):
    response = client.post(
        "/api/v1/celstudio/series/project-1/speech-media",
        content=b"trusted-audio-content",
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    stored = response.json()
    return take.model_copy(update={
        "media_uri": stored["uri"],
        "content_sha256": stored["sha256"],
    })


def test_http_registration_resets_spoofed_approval_and_review_requires_scope(tmp_path):
    client, auth, _ = configured_client(tmp_path)
    auth.scopes = frozenset({"speech:write", "dialogue:write", "dialogue:read"})
    client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    response = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": upload_take_media(client, make_take()).model_dump(mode="json")},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "needs_review"
    assert response.json()["take"]["review_status"] == "needs_review"

    denied = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes/take-1/review",
        json={"decision": "approved", "expected_revision": 1},
    )
    assert denied.status_code == 403

    auth.scopes = frozenset({"speech:review"})
    approved = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes/take-1/review",
        json={"decision": "approved", "expected_revision": 1, "note": "checked"},
    )
    assert approved.status_code == 200
    assert approved.json()["reviewer_user_id"] == "user-1"
    assert approved.json()["status"] == "approved"


def test_lipsync_import_uses_server_review_state_not_client_take_status(tmp_path):
    client, auth, adapter = configured_client(tmp_path)
    auth.scopes = frozenset({"scripts:write", "speech:write", "speech:read", "dialogue:write", "dialogue:read"})
    line_response = client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    assert line_response.status_code == 201
    uploaded = upload_take_media(client, make_take(TakeReviewStatus.APPROVED))
    client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": uploaded.model_dump(mode="json")},
    )
    payload = {
        "line_id": "line-1", "take_id": "take-1",
        "take_content_sha256": uploaded.content_sha256,
        "shot_id": "shot-1", "actor_id": "actor-1",
        "expected_revision": 1, "replace_existing_mouth_keys": False,
    }
    denied = client.post(
        "/api/v1/celstudio/series/project-1/episodes/ep-1/speech-lipsync-import",
        json=payload,
    )
    assert denied.status_code == 409
    assert adapter.revision == 1

    auth.scopes = frozenset({"speech:review"})
    approved = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes/take-1/review",
        json={"decision": "approved", "expected_revision": 1},
    )
    assert approved.status_code == 200

    auth.scopes = frozenset({"scripts:write", "speech:read", "dialogue:read"})
    imported = client.post(
        "/api/v1/celstudio/series/project-1/episodes/ep-1/speech-lipsync-import",
        json=payload,
    )
    assert imported.status_code == 200, imported.text
    assert adapter.revision == 2
    assert adapter.script["shots"][0]["actions"]


def test_lipsync_import_rejects_client_take_hash_mismatch(tmp_path):
    client, auth, adapter = configured_client(tmp_path)
    auth.scopes = frozenset({"scripts:write", "speech:write", "speech:review", "speech:read", "dialogue:write", "dialogue:read"})
    client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    uploaded = upload_take_media(client, make_take())
    client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": uploaded.model_dump(mode="json")},
    )
    client.post(
        "/api/v1/celstudio/series/project-1/speech-takes/take-1/review",
        json={"decision": "approved", "expected_revision": 1},
    )
    payload = {
        "line_id": "line-1", "take_id": "take-1",
        "take_content_sha256": "b" * 64,
        "shot_id": "shot-1", "actor_id": "actor-1",
        "expected_revision": 1, "replace_existing_mouth_keys": False,
    }
    response = client.post(
        "/api/v1/celstudio/series/project-1/episodes/ep-1/speech-lipsync-import",
        json=payload,
    )
    assert response.status_code == 409
    assert adapter.revision == 1


def test_dialogue_http_registry_rejects_client_edits_to_existing_line_id(tmp_path):
    client, auth, _ = configured_client(tmp_path)
    auth.scopes = frozenset({"dialogue:write"})
    first = client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    assert first.status_code == 201
    changed = make_line().model_copy(update={"text": "客户端篡改后的台词"})
    conflict = client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": changed.model_dump(mode="json")},
    )
    assert conflict.status_code == 409


def test_speech_take_cannot_be_registered_without_authoritative_dialogue_line(tmp_path):
    client, auth, _ = configured_client(tmp_path)
    auth.scopes = frozenset({"speech:write", "dialogue:read"})
    response = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": make_take().model_dump(mode="json")},
    )
    assert response.status_code == 404



def test_take_registration_rejects_client_digest_without_server_uploaded_blob(tmp_path):
    client, auth, _ = configured_client(tmp_path)
    auth.scopes = frozenset({"speech:write", "dialogue:write", "dialogue:read"})
    client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    forged = make_take().model_dump(mode="json")
    response = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": forged},
    )
    assert response.status_code == 422
    assert "content-addressed asset" in response.json()["detail"]


def test_take_registration_and_lipsync_import_reject_tampered_server_blob(tmp_path):
    client, auth, adapter = configured_client(tmp_path)
    auth.scopes = frozenset({"speech:write", "dialogue:write", "dialogue:read"})
    client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    uploaded = upload_take_media(client, make_take())
    digest = uploaded.content_sha256
    media_path = Path(tmp_path / "speech-media") / digest[:2] / digest[2:]
    media_path.write_bytes(b"tampered-audio")
    response = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": uploaded.model_dump(mode="json")},
    )
    assert response.status_code == 422
    assert "integrity" in response.json()["detail"]
    assert adapter.revision == 1



def test_lipsync_import_rehashes_audio_after_approval_before_timeline_write(tmp_path):
    client, auth, adapter = configured_client(tmp_path)
    auth.scopes = frozenset({
        "scripts:write", "speech:write", "speech:review", "speech:read",
        "dialogue:write", "dialogue:read",
    })
    client.post(
        "/api/v1/celstudio/series/project-1/dialogue-lines",
        json={"line": make_line().model_dump(mode="json")},
    )
    uploaded = upload_take_media(client, make_take())
    registered = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes",
        json={"take": uploaded.model_dump(mode="json")},
    )
    assert registered.status_code == 201, registered.text
    approved = client.post(
        "/api/v1/celstudio/series/project-1/speech-takes/take-1/review",
        json={"decision": "approved", "expected_revision": 1},
    )
    assert approved.status_code == 200, approved.text

    digest = uploaded.content_sha256
    media_path = Path(tmp_path / "speech-media") / digest[:2] / digest[2:]
    media_path.write_bytes(b"tampered-after-approval")
    response = client.post(
        "/api/v1/celstudio/series/project-1/episodes/ep-1/speech-lipsync-import",
        json={
            "line_id": "line-1", "take_id": "take-1",
            "take_content_sha256": digest,
            "shot_id": "shot-1", "actor_id": "actor-1",
            "expected_revision": 1, "replace_existing_mouth_keys": False,
        },
    )
    assert response.status_code == 422
    assert "integrity" in response.json()["detail"]
    assert adapter.revision == 1
