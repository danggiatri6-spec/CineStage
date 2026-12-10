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


def test_approved_revision_listing_is_scoped_to_tenant_project_and_shot(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    first = new_revision()
    first["project_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    first["shot_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    record_a = store.create_revision(first, created_by="director-a", tenant_id="tenant-a")
    store.approve_revision(record_a.revision_id, approved_by="reviewer-a")

    other_tenant = new_revision()
    other_tenant["project_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    other_tenant["shot_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    record_b = store.create_revision(other_tenant, created_by="director-b", tenant_id="tenant-b")
    store.approve_revision(record_b.revision_id, approved_by="reviewer-b")

    other_project = new_revision()
    other_project["project_id"] = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    other_project["shot_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    record_c = store.create_revision(other_project, created_by="director-c", tenant_id="tenant-a")
    store.approve_revision(record_c.revision_id, approved_by="reviewer-c")

    other_shot = new_revision()
    other_shot["project_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    other_shot["shot_id"] = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    record_d = store.create_revision(other_shot, created_by="director-d", tenant_id="tenant-a")
    store.approve_revision(record_d.revision_id, approved_by="reviewer-d")

    results = store.list_approved_revisions(
        tenant_id="tenant-a", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", shot_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    )
    assert [item.revision_id for item in results] == [record_a.revision_id]
    assert results[0].tenant_id == "tenant-a"
    assert results[0].project_id == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def test_legacy_revision_rows_without_tenant_binding_are_not_visible(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    store = RevisionStore(database)
    record = store.create_revision(new_revision(), created_by="legacy")
    store.approve_revision(record.revision_id, approved_by="reviewer")
    with store._connect() as db:
        db.execute("UPDATE director_revisions SET tenant_id=NULL WHERE revision_id=?", (record.revision_id,))
    assert store.list_approved_revisions(
        tenant_id="tenant-a", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    ) == []


def test_tenant_scoped_approval_cannot_mutate_another_tenants_revision(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    intent = new_revision()
    intent["project_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    record = store.create_revision(intent, created_by="director", tenant_id="tenant-a")
    with pytest.raises(KeyError):
        store.approve_revision(
            record.revision_id, approved_by="intruder",
            tenant_id="tenant-b", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        )
    assert store.get_revision(record.revision_id).status == "draft"
    approved = store.approve_revision(
        record.revision_id, approved_by="reviewer",
        tenant_id="tenant-a", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    )
    assert approved.status == "approved"


def test_child_revision_cannot_cross_tenant_or_project_boundary(tmp_path):
    store = RevisionStore(tmp_path / "director.sqlite3")
    parent_intent = new_revision()
    parent_intent["project_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    parent = store.create_revision(parent_intent, created_by="director", tenant_id="tenant-a")

    cross_tenant = new_revision(parent.revision_id)
    cross_tenant["project_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    with pytest.raises(DirectorIntentError):
        store.create_revision(cross_tenant, created_by="intruder", tenant_id="tenant-b")

    cross_project = new_revision(parent.revision_id)
    cross_project["project_id"] = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    with pytest.raises(DirectorIntentError):
        store.create_revision(cross_project, created_by="director", tenant_id="tenant-a")

    with pytest.raises(DirectorIntentError):
        store.create_child_revision(
            parent.revision_id, {**new_revision(), "project_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}, created_by="director"
        )
