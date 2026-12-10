from pathlib import Path
import pytest

from cinestage.execution.scene_store import (
    SQLiteSceneReviewTaskRepository, SceneReviewTaskConflict, SceneReviewTaskNotFound,
)
from cinestage.execution.scene_worker import SceneReviewTask


def make_task(task_id="review-1", path="/tmp/video.mp4"):
    return SceneReviewTask(
        task_id=task_id, tenant_id="tenant-1", project_id="project-1",
        video_path=path, shot_ids=("shot-1", "shot-2"),
        asset_snapshot_id="bible:r2", asset_snapshot_sha256="a" * 64,
    )


def test_enqueue_is_idempotent_and_rejects_mutated_input(tmp_path):
    repo = SQLiteSceneReviewTaskRepository(tmp_path / "scene.db")
    assert repo.enqueue(make_task()) == (True, "review-1")
    assert repo.enqueue(make_task()) == (False, "review-1")
    with pytest.raises(SceneReviewTaskConflict, match="different immutable input"):
        repo.enqueue(make_task(path="/tmp/other.mp4"))


def test_claim_lease_complete_and_project_scope(tmp_path):
    repo = SQLiteSceneReviewTaskRepository(tmp_path / "scene.db")
    repo.enqueue(make_task())
    claimed = repo.claim_next("worker-a", lease_seconds=30)
    assert claimed.task_id == "review-1"
    with pytest.raises(SceneReviewTaskConflict, match="owned by another"):
        repo.renew_lease("review-1", "worker-b", lease_seconds=30)
    repo.renew_lease("review-1", "worker-a", lease_seconds=30)
    repo.complete("review-1", "worker-a", result={"findings": []})
    stored = repo.get("review-1", tenant_id="tenant-1", project_id="project-1")
    assert stored["status"] == "succeeded"
    assert stored["result"] == {"findings": []}
    with pytest.raises(SceneReviewTaskNotFound):
        repo.get("review-1", tenant_id="tenant-1", project_id="other-project")


def test_failed_task_retries_then_becomes_terminal(tmp_path):
    repo = SQLiteSceneReviewTaskRepository(
        tmp_path / "scene.db", max_attempts=2, retry_delay_seconds=0,
    )
    repo.enqueue(make_task())
    first = repo.claim_next("worker-a", lease_seconds=30)
    repo.fail(first.task_id, "worker-a", error="transient")
    second = repo.claim_next("worker-b", lease_seconds=30)
    assert second.task_id == first.task_id
    repo.fail(second.task_id, "worker-b", error="permanent")
    assert repo.claim_next("worker-c", lease_seconds=30) is None
    stored = repo.get("review-1", tenant_id="tenant-1", project_id="project-1")
    assert stored["status"] == "failed"
    assert stored["attempts"] == 2


def test_expired_lease_is_reclaimed_by_another_worker(tmp_path):
    repo = SQLiteSceneReviewTaskRepository(tmp_path / "scene.db")
    repo.enqueue(make_task())
    repo.claim_next("worker-a", lease_seconds=1)
    # Move expiry into the past to avoid timing-sensitive sleeps.
    import sqlite3
    with sqlite3.connect(tmp_path / "scene.db") as db:
        db.execute("UPDATE scene_review_tasks SET lease_expires_at='2000-01-01T00:00:00+00:00'")
    recovered = repo.claim_next("worker-b", lease_seconds=30)
    assert recovered.task_id == "review-1"
    with pytest.raises(SceneReviewTaskConflict):
        repo.complete("review-1", "worker-a", result={})
