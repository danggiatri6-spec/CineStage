import pytest

from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
from cinestage.execution.first_frame_composer import (
    CompositeArtifact, FirstFrameRequest, FrameReference, MultiReferenceFirstFrameComposer,
)


class Renderer:
    renderer_id = "renderer"
    renderer_version = "1"
    workflow_version = "wf1"

    def render(self, request):
        return CompositeArtifact(
            uri="https://media.example/composite.png", content_sha256="c" * 64,
            mime_type="image/png", width=request.width, height=request.height,
            renderer_id=self.renderer_id, renderer_version=self.renderer_version,
            workflow_version=self.workflow_version,
            source_reference_ids=tuple(x.reference_id for x in request.references),
            source_reference_hashes=tuple(x.content_sha256 for x in request.references),
        )


def make_review():
    request = FirstFrameRequest(
        project_id="p1", episode_id="e1", shot_id="s1",
        references=(
            FrameReference(reference_id="r1", asset_id="a1", asset_version_id="v1",
                role="character", content_sha256="a" * 64, uri="https://media.example/a.png", approved=True),
            FrameReference(reference_id="r2", asset_id="a2", asset_version_id="v2",
                role="scene", content_sha256="b" * 64, uri="https://media.example/b.png", approved=True),
        ),
        composition_instruction="Compose a medium shot.",
    )
    return MultiReferenceFirstFrameComposer(Renderer()).prepare(request, review_id="review-1")


def test_persisted_approval_is_verified_and_bound_to_exact_artifact(tmp_path):
    store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    descriptor = store.approve(
        make_review(), tenant_id="tenant-a", reviewer_id="creator-7", approved_at="2026-12-10T12:00:00Z"
    )
    assert store.verify_descriptor(descriptor)
    changed = dict(descriptor, content_sha256="d" * 64)
    assert not store.verify_descriptor(changed)
    changed = dict(descriptor, shot_id="other-shot")
    assert not store.verify_descriptor(changed)
    changed = dict(descriptor, approval_token="forged")
    assert not store.verify_descriptor(changed)
    changed = dict(descriptor, uri="https://attacker.example/replace.png")
    assert not store.verify_descriptor(changed)
    changed = dict(descriptor, source_reference_ids=["substituted"])
    assert not store.verify_descriptor(changed)


def test_review_can_only_be_approved_once(tmp_path):
    store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    review = make_review()
    store.approve(review, tenant_id="tenant-a", reviewer_id="creator-7", approved_at="2026-12-10T12:00:00Z")
    with pytest.raises(ValueError, match="immutable"):
        store.approve(review, tenant_id="tenant-a", reviewer_id="creator-8", approved_at="2026-12-10T12:01:00Z")


def test_approval_timestamp_must_be_timezone_aware_iso8601():
    review = make_review()
    with pytest.raises(ValueError, match="ISO-8601"):
        MultiReferenceFirstFrameComposer.approve(review, reviewer_id="creator", approved_at="yesterday")
    with pytest.raises(ValueError, match="timezone"):
        MultiReferenceFirstFrameComposer.approve(review, reviewer_id="creator", approved_at="2026-12-10T12:00:00")


def test_approval_records_are_tenant_scoped(tmp_path):
    store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    descriptor = store.approve(make_review(), tenant_id="tenant-a", reviewer_id="creator", approved_at="2026-12-10T12:00:00Z")
    assert store.verify_descriptor(descriptor)
    other_tenant = dict(descriptor, tenant_id="tenant-b")
    assert not store.verify_descriptor(other_tenant)


def test_existing_global_reference_unique_schema_is_migrated_without_data_loss(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE first_frame_approvals (
                tenant_id TEXT NOT NULL, review_id TEXT NOT NULL,
                project_id TEXT NOT NULL, episode_id TEXT NOT NULL, shot_id TEXT NOT NULL,
                artifact_sha256 TEXT NOT NULL, artifact_uri TEXT NOT NULL, mime_type TEXT NOT NULL,
                reference_id TEXT NOT NULL UNIQUE, approval_token_sha256 TEXT NOT NULL UNIQUE,
                reviewer_id TEXT NOT NULL, approved_at TEXT NOT NULL,
                source_reference_ids TEXT NOT NULL, source_reference_hashes TEXT NOT NULL,
                PRIMARY KEY (tenant_id, review_id)
            )
        """)
        db.execute(
            "INSERT INTO first_frame_approvals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("tenant-a", "review-old", "p", "e", "s", "a" * 64,
             "https://media.example/a.png", "image/png", "shared-ref", "t" * 64,
             "reviewer", "2026-12-10T12:00:00Z", "[]", "[]")
        )

    FirstFrameApprovalStore(path)
    with sqlite3.connect(path) as db:
        rows = db.execute(
            "SELECT tenant_id, review_id, reference_id FROM first_frame_approvals"
        ).fetchall()
        schema = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='first_frame_approvals'"
        ).fetchone()[0]
    assert rows == [("tenant-a", "review-old", "shared-ref")]
    assert "reference_id TEXT NOT NULL UNIQUE" not in schema
    assert "UNIQUE (tenant_id, reference_id)" in schema


def test_identical_composite_reference_can_be_approved_by_separate_tenants(tmp_path):
    store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    review_a = make_review()
    review_b = make_review()
    descriptor_a = store.approve(
        review_a, tenant_id="tenant-a", reviewer_id="creator-a",
        approved_at="2026-12-10T12:00:00Z",
    )
    descriptor_b = store.approve(
        review_b, tenant_id="tenant-b", reviewer_id="creator-b",
        approved_at="2026-12-10T12:00:00Z",
    )
    assert descriptor_a["reference_id"] == descriptor_b["reference_id"]
    assert store.verify_descriptor(descriptor_a)
    assert store.verify_descriptor(descriptor_b)


def test_approved_reference_descriptor_is_retrieved_and_verified_without_bearer_token(tmp_path):
    store = FirstFrameApprovalStore(tmp_path / "approvals.sqlite3")
    store.approve(make_review(), tenant_id="tenant-a", reviewer_id="creator",
                  approved_at="2026-12-10T12:00:00Z")
    descriptor = store.get_approved_reference(tenant_id="tenant-a", project_id="p1", review_id="review-1")
    assert descriptor is not None
    assert "approval_token" not in descriptor
    assert store.verify_approved_reference(descriptor)
    assert not store.verify_approved_reference(dict(descriptor, shot_id="other-shot"))
    assert store.get_approved_reference(tenant_id="tenant-b", project_id="p1", review_id="review-1") is None