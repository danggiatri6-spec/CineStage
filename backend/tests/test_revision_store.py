import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest

from cinestage.director import RevisionStore
from cinestage.director.errors import DirectorIntentError

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures/director_intent_two_person_handoff.v1.json").read_text()
)


def new_revision(parent_revision_id=None):
    data = copy.deepcopy(FIXTURE)
    data["revision_id"] = str(uuid4())
    data["parent_revision_id"] = parent_revision_id
    data["status"] = "draft"
    return data


def test_revision_store_persists_and_verifies_content_hash(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    record = store.create_revision(new_revision(), created_by="director")
    assert record.status == "draft"
    assert store.verify_integrity(record.revision_id)
    assert record.content["prop_state_events"][1]["actor_id"] == "woman"


def test_approved_revision_is_immutable_and_lockable(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    record = store.create_revision(new_revision(), created_by="director")
    before_hash = record.content_sha256

    approved = store.approve_revision(record.revision_id, approved_by="human-director")
    assert approved.status == "approved"
    assert approved.content_sha256 == before_hash
    assert approved.approved_by == "human-director"

    locked = store.lock_revision(record.revision_id)
    assert locked.status == "locked"
    assert locked.content_sha256 == before_hash

    with pytest.raises(DirectorIntentError):
        store.approve_revision(record.revision_id, approved_by="another-reviewer")
    with pytest.raises(DirectorIntentError):
        store.lock_revision(record.revision_id)


def test_child_revision_requires_existing_parent_and_keeps_lineage(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    parent = store.create_revision(new_revision(), created_by="director")
    child = store.create_revision(
        new_revision(parent.revision_id), created_by="director"
    )
    assert child.parent_revision_id == parent.revision_id
    assert [item.revision_id for item in store.list_revisions(parent.intent_id)] == [
        parent.revision_id, child.revision_id
    ]


def test_new_revision_cannot_start_approved_or_locked(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    data = new_revision()
    data["status"] = "approved"
    with pytest.raises(DirectorIntentError):
        store.create_revision(data, created_by="director")


def test_parent_from_another_intent_is_rejected(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    parent = store.create_revision(new_revision(), created_by="director")
    child = new_revision(parent.revision_id)
    child["intent_id"] = str(uuid4())
    with pytest.raises(DirectorIntentError):
        store.create_revision(child, created_by="director")

def test_child_revision_helper_binds_parent_and_diff_reports_changed_fields(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    parent = store.create_revision(new_revision(), created_by="director")
    child_payload = new_revision()
    child_payload["performances"][0]["performance_notes"] = "Hold eye contact before reaching"
    child = store.create_child_revision(
        parent.revision_id, child_payload, created_by="director"
    )
    assert child.parent_revision_id == parent.revision_id
    changes = store.diff_revisions(parent.revision_id, child.revision_id)
    assert any(
        change.path.endswith("/performance_notes")
        and change.after == "Hold eye contact before reaching"
        for change in changes
    )
