import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from cinestage.editorial.dialogue import SpeechTake, TakeReviewStatus
from cinestage.execution.speech_store import (
    SQLiteSpeechGenerationStore,
    SpeechIdempotencyConflict,
    SpeechJobStateError,
)


def make_take():
    return SpeechTake(
        take_id="take-1", line_id="line-1", media_uri="asset://speech/take-1.wav",
        content_sha256="a" * 64, duration_samples=48000, sample_rate=48000, channels=1,
        provider_id="test-provider", voice_profile_revision=1,
        review_status=TakeReviewStatus.NEEDS_REVIEW,
    )


def make_job(store, digest=None):
    return store.create_or_get(
        tenant_id="tenant-1", project_id="project-1", idempotency_key="request-1",
        request_sha256=digest or store.request_digest({"line_id": "line-1", "text": "你好"}),
    )


def test_create_or_get_is_idempotent_and_scoped(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    first = make_job(store)
    again = make_job(store)
    assert first["job_id"] == again["job_id"]
    other_project = store.create_or_get(
        tenant_id="tenant-1", project_id="project-2", idempotency_key="request-1",
        request_sha256=first["request_sha256"],
    )
    assert other_project["job_id"] != first["job_id"]


def test_idempotency_key_cannot_be_reused_for_different_request(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    make_job(store)
    with pytest.raises(SpeechIdempotencyConflict):
        make_job(store, store.request_digest({"line_id": "line-1", "text": "换了台词"}))


def test_lease_claim_blocks_concurrent_worker_and_recovers_after_expiry(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3", lease_seconds=10)
    job = make_job(store)
    first = store.claim(job["job_id"])
    assert first and first["lease_token"]
    assert store.claim(job["job_id"]) is None
    with sqlite3.connect(store.database_path) as db:
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        db.execute("UPDATE speech_generation_jobs SET lease_expires_at=? WHERE job_id=?", (expired, job["job_id"]))
    second = store.claim(job["job_id"])
    assert second and second["lease_token"] != first["lease_token"]
    with pytest.raises(SpeechJobStateError):
        store.complete(job_id=job["job_id"], lease_token=first["lease_token"], take=make_take())


def test_complete_persists_take_and_is_readable_after_reopen(tmp_path):
    path = tmp_path / "speech.sqlite3"
    store = SQLiteSpeechGenerationStore(path)
    job = make_job(store)
    claim = store.claim(job["job_id"])
    completed = store.complete(job_id=job["job_id"], lease_token=claim["lease_token"], take=make_take())
    reopened = SQLiteSpeechGenerationStore(path)
    persisted = reopened.get(job["job_id"])
    assert completed["status"] == "succeeded"
    assert persisted["status"] == "succeeded"
    assert reopened.take_from_job(persisted).take_id == "take-1"
    assert reopened.claim(job["job_id"]) is None


def test_only_current_lease_owner_can_renew_or_fail(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    job = make_job(store)
    claim = store.claim(job["job_id"])
    assert store.renew_lease(job_id=job["job_id"], lease_token=claim["lease_token"])
    assert not store.renew_lease(job_id=job["job_id"], lease_token="stale-token")
    with pytest.raises(SpeechJobStateError):
        store.fail(job_id=job["job_id"], lease_token="stale-token", error="no")
    failed = store.fail(job_id=job["job_id"], lease_token=claim["lease_token"], error="provider failed")
    assert failed["status"] == "failed"



def test_expired_lease_cannot_be_renewed_or_commit(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3", lease_seconds=10)
    job = make_job(store)
    claim = store.claim(job["job_id"])
    with sqlite3.connect(store.database_path) as db:
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        db.execute("UPDATE speech_generation_jobs SET lease_expires_at=? WHERE job_id=?", (expired, job["job_id"]))
    assert not store.renew_lease(job_id=job["job_id"], lease_token=claim["lease_token"])
    with pytest.raises(SpeechJobStateError):
        store.complete(job_id=job["job_id"], lease_token=claim["lease_token"], take=make_take())
