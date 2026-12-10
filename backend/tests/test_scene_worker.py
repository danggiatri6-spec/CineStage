from pathlib import Path

from cinestage.execution.scene_detection import SceneDetectionResult, SceneFrame
from cinestage.execution.scene_review import ContinuityReview
from cinestage.execution.scene_worker import SceneReviewTask, SceneReviewWorker


class Repo:
    def __init__(self, task):
        self.task, self.completed, self.failed = task, [], []

    def claim_next(self, worker_id, *, lease_seconds):
        task, self.task = self.task, None
        return task

    def complete(self, task_id, worker_id, *, result):
        self.completed.append(result)

    def fail(self, task_id, worker_id, *, error):
        self.failed.append(error)


class Publisher:
    def __init__(self):
        self.calls = []

    def publish(self, **kwargs):
        self.calls.append(kwargs)
        return "https://media.example/signed/sheet.jpg"


class VLM:
    def review_image(self, **kwargs):
        return {
            "provider_id": "remote-vlm", "model_id": "vision",
            "findings": [], "overall_assessment": "No visible continuity issues.",
        }


def task(path):
    return SceneReviewTask(
        task_id="review-1", tenant_id="tenant-1", project_id="project-1",
        video_path=str(path), shot_ids=("shot-1", "shot-2"),
        asset_snapshot_id="bible:r2", asset_snapshot_sha256="a" * 64,
    )


def detector(path, output_dir, **kwargs):
    return SceneDetectionResult(
        video_path=str(path), frame_rate=24, scene_count=2,
        frames=(SceneFrame(1, 0, 0.0, "f1.jpg"), SceneFrame(2, 24, 1.0, "f2.jpg")),
        contact_sheet_path="sheet.jpg",
    )


def test_scene_review_worker_completes_cpu_then_remote_vlm(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    repo, publisher = Repo(task(video)), Publisher()
    worker = SceneReviewWorker(
        repo, publisher, VLM(), allowed_media_hosts=frozenset({"media.example"}),
        worker_id="cpu-1", detector=detector,
    )
    result = worker.run_once()
    assert result["scene_count"] == 2
    assert result["review"]["provider_id"] == "remote-vlm"
    assert len(repo.completed) == 1
    assert not repo.failed


def test_scene_review_worker_fails_oversized_video_without_vlm(tmp_path):
    video = tmp_path / "large.mp4"
    video.write_bytes(b"123456")
    repo = Repo(task(video))
    worker = SceneReviewWorker(
        repo, Publisher(), VLM(), allowed_media_hosts=frozenset({"media.example"}),
        worker_id="cpu-1", limits=__import__(
            "cinestage.execution.scene_worker", fromlist=["SceneReviewWorkerLimits"]
        ).SceneReviewWorkerLimits(max_video_bytes=5), detector=detector,
    )
    result = worker.run_once()
    assert "byte limits" in result["error"]
    assert repo.failed
    assert not repo.completed


def test_scene_review_task_rejects_unscoped_or_invalid_snapshot():
    import pytest

    with pytest.raises(ValueError, match="lowercase SHA-256"):
        SceneReviewTask(
            task_id="t", tenant_id="tenant", project_id="project", video_path="/tmp/v.mp4",
            shot_ids=("s1",), asset_snapshot_id="bible:r1", asset_snapshot_sha256="not-a-hash",
        )
