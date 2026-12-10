import pytest

from cinestage.editorial.dialogue import DialogueLine
from cinestage.editorial.dialogue_store import (
    SQLiteDialogueLineStore, DialogueLineConflict, DialogueLineNotFound,
)


def make_line(text="你好"):
    return DialogueLine(
        line_id="line-1", character_id="hero", text=text,
        locale="zh-CN", voice_profile_id="voice-1",
        start_frame=0, end_frame=48, shot_id="shot-1",
    )


def test_dialogue_line_registration_is_immutable_and_idempotent(tmp_path):
    store = SQLiteDialogueLineStore(tmp_path / "dialogue.sqlite3")
    first = store.register(
        make_line(), tenant_id="tenant-1", project_id="project-1", created_by="user-1"
    )
    second = store.register(
        make_line(), tenant_id="tenant-1", project_id="project-1", created_by="user-2"
    )
    assert first["content_sha256"] == second["content_sha256"]
    assert store.get("line-1", tenant_id="tenant-1", project_id="project-1").text == "你好"


def test_dialogue_line_id_cannot_be_reused_with_modified_text(tmp_path):
    store = SQLiteDialogueLineStore(tmp_path / "dialogue.sqlite3")
    store.register(make_line(), tenant_id="tenant-1", project_id="project-1", created_by="user-1")
    with pytest.raises(DialogueLineConflict, match="different dialogue content"):
        store.register(
            make_line("改过的台词"), tenant_id="tenant-1", project_id="project-1",
            created_by="user-1",
        )


def test_dialogue_registry_isolated_by_tenant_and_project(tmp_path):
    store = SQLiteDialogueLineStore(tmp_path / "dialogue.sqlite3")
    store.register(make_line(), tenant_id="tenant-1", project_id="project-1", created_by="user-1")
    with pytest.raises(DialogueLineNotFound):
        store.get("line-1", tenant_id="tenant-2", project_id="project-1")
    with pytest.raises(DialogueLineNotFound):
        store.get("line-1", tenant_id="tenant-1", project_id="project-2")
