import pytest

from cinestage.editorial.dialogue import AlignmentStatus, SpeechAlignment, SpeechTake, TakeReviewStatus
from cinestage.editorial.speech_review_store import (
    SQLiteSpeechReviewStore, SpeechReviewConflict, SpeechReviewNotFound,
)


def make_take(*, take_id="take-1", digest="a" * 64, review=TakeReviewStatus.APPROVED):
    return SpeechTake(
        take_id=take_id, line_id="line-1",
        media_uri="asset://speech/take-1.wav", content_sha256=digest,
        duration_samples=48000, sample_rate=48000, channels=1,
        voice_profile_revision=1, alignment_status=AlignmentStatus.MANUAL,
        review_status=review,
        alignment=(SpeechAlignment(
            start_sample=0, end_sample=12000, label="AA",
            phoneme="a", viseme="AA",
        ),),
    )


def test_registration_discards_client_approved_state_and_requires_server_review(tmp_path):
    store = SQLiteSpeechReviewStore(tmp_path / "review.sqlite3")
    record = store.register(make_take(), tenant_id="tenant-1", project_id="project-1")
    assert record["status"] == "needs_review"
    assert record["take"].review_status == TakeReviewStatus.NEEDS_REVIEW
    with pytest.raises(SpeechReviewConflict, match="not been approved"):
        store.get_approved_take("take-1", tenant_id="tenant-1", project_id="project-1")


def test_only_authenticated_review_transition_approves_take_and_is_revision_checked(tmp_path):
    store = SQLiteSpeechReviewStore(tmp_path / "review.sqlite3")
    store.register(make_take(review=TakeReviewStatus.NEEDS_REVIEW),
                   tenant_id="tenant-1", project_id="project-1")
    approved = store.review(
        "take-1", tenant_id="tenant-1", project_id="project-1",
        reviewer_user_id="reviewer-7", decision="approved", expected_revision=1,
        note="Lip sync checked",
    )
    assert approved["status"] == "approved"
    assert approved["revision"] == 2
    assert approved["reviewer_user_id"] == "reviewer-7"
    assert approved["take"].review_status == TakeReviewStatus.APPROVED
    take = store.get_approved_take("take-1", tenant_id="tenant-1", project_id="project-1")
    assert take.review_status == TakeReviewStatus.APPROVED
    with pytest.raises(SpeechReviewConflict, match="revision conflict"):
        store.review(
            "take-1", tenant_id="tenant-1", project_id="project-1",
            reviewer_user_id="reviewer-8", decision="rejected", expected_revision=1,
        )


def test_review_ledger_isolated_by_tenant_and_project(tmp_path):
    store = SQLiteSpeechReviewStore(tmp_path / "review.sqlite3")
    store.register(make_take(), tenant_id="tenant-1", project_id="project-1")
    with pytest.raises(SpeechReviewNotFound):
        store.get("take-1", tenant_id="tenant-2", project_id="project-1")
    with pytest.raises(SpeechReviewNotFound):
        store.get("take-1", tenant_id="tenant-1", project_id="project-2")


def test_same_take_id_cannot_be_re_registered_with_different_content(tmp_path):
    store = SQLiteSpeechReviewStore(tmp_path / "review.sqlite3")
    store.register(make_take(), tenant_id="tenant-1", project_id="project-1")
    with pytest.raises(SpeechReviewConflict, match="different content"):
        store.register(
            make_take(digest="b" * 64), tenant_id="tenant-1", project_id="project-1"
        )


def test_rejected_take_cannot_be_approved_after_review(tmp_path):
    store = SQLiteSpeechReviewStore(tmp_path / "review.sqlite3")
    store.register(make_take(), tenant_id="tenant-1", project_id="project-1")
    store.review(
        "take-1", tenant_id="tenant-1", project_id="project-1",
        reviewer_user_id="reviewer-7", decision="rejected", expected_revision=1,
    )
    with pytest.raises(SpeechReviewConflict):
        store.get_approved_take("take-1", tenant_id="tenant-1", project_id="project-1")
    with pytest.raises(SpeechReviewConflict):
        store.review(
            "take-1", tenant_id="tenant-1", project_id="project-1",
            reviewer_user_id="reviewer-8", decision="approved", expected_revision=2,
        )
