"""Separate CPU scene-review worker pipeline.

This queue is intentionally separate from provider generation jobs: scene
analysis is deterministic CPU preprocessing followed by an injected remote
VLM call. Implementations of the repository and media publisher must enforce
tenant/project authorization and durable storage.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Any, Protocol

from .scene_detection import SceneDetectionResult, detect_scenes_and_contact_sheet
from .scene_review import ContinuityReview, RemoteVLMClient, review_contact_sheet
from .leases import LeaseHeartbeat


@dataclass(frozen=True)
class SceneReviewTask:
    task_id: str
    tenant_id: str
    project_id: str
    video_path: str
    shot_ids: tuple[str, ...]
    asset_snapshot_id: str
    asset_snapshot_sha256: str

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value.strip() for value in (
            self.task_id, self.tenant_id, self.project_id, self.video_path,
            self.asset_snapshot_id, self.asset_snapshot_sha256,
        )):
            raise ValueError("scene-review task identity and scope fields must be non-empty")
        if len(self.asset_snapshot_sha256) != 64 or any(
            char not in "0123456789abcdef" for char in self.asset_snapshot_sha256
        ):
            raise ValueError("asset_snapshot_sha256 must be a lowercase SHA-256 digest")
        if not self.shot_ids or any(not isinstance(item, str) or not item.strip() for item in self.shot_ids):
            raise ValueError("scene-review task requires non-empty shot IDs")


class SceneReviewTaskRepository(Protocol):
    def claim_next(self, worker_id: str, *, lease_seconds: int) -> SceneReviewTask | None: ...
    def complete(self, task_id: str, worker_id: str, *, result: dict[str, Any]) -> None: ...
    def fail(self, task_id: str, worker_id: str, *, error: str) -> None: ...


class ContactSheetPublisher(Protocol):
    def publish(
        self, *, local_path: str, tenant_id: str, project_id: str, task_id: str,
    ) -> str:
        """Persist under project scope and return a signed HTTPS read URI."""
        ...


@dataclass(frozen=True)
class SceneReviewWorkerLimits:
    max_video_bytes: int = 2_000_000_000
    max_scenes: int = 24
    lease_seconds: int = 300
    output_directory: str = "/var/tmp/cinestage-scene-review"

    def __post_init__(self) -> None:
        if self.max_video_bytes < 1 or self.max_scenes < 1 or self.lease_seconds < 3:
            raise ValueError("scene review worker limits must be positive and lease >= 3")


class SceneReviewWorker:
    """Run one claimed scene-review task; never loads local ML weights."""

    def __init__(
        self, repository: SceneReviewTaskRepository, publisher: ContactSheetPublisher,
        vlm_client: RemoteVLMClient, *, allowed_media_hosts: frozenset[str],
        worker_id: str, limits: SceneReviewWorkerLimits = SceneReviewWorkerLimits(),
        detector=detect_scenes_and_contact_sheet,
    ):
        if not worker_id or not worker_id.strip():
            raise ValueError("worker_id must be non-empty")
        if not allowed_media_hosts:
            raise ValueError("at least one trusted media host is required")
        self.repository, self.publisher, self.vlm_client = repository, publisher, vlm_client
        self.allowed_media_hosts, self.worker_id = allowed_media_hosts, worker_id
        self.limits, self.detector = limits, detector

    def run_once(self) -> dict[str, Any] | None:
        task = self.repository.claim_next(self.worker_id, lease_seconds=self.limits.lease_seconds)
        if task is None:
            return None
        try:
            with LeaseHeartbeat(
                self.repository, task.task_id, self.worker_id, self.limits.lease_seconds,
            ) as heartbeat:
                payload = self._process(task)
            if heartbeat.error is not None:
                raise RuntimeError(f"scene-review lease heartbeat failed: {heartbeat.error}")
            self.repository.complete(task.task_id, self.worker_id, result=payload)
            return payload
        except Exception as exc:
            self.repository.fail(
                task.task_id, self.worker_id,
                error=f"{type(exc).__name__}: {str(exc)[:1000]}",
            )
            return {"task_id": task.task_id, "error": f"{type(exc).__name__}: {str(exc)[:1000]}"}

    def _process(self, task: SceneReviewTask) -> dict[str, Any]:
        video_path = Path(task.video_path).resolve(strict=True)
        if not video_path.is_file():
            raise ValueError("claimed scene-review input is not a regular file")
        size = video_path.stat().st_size
        if size < 1 or size > self.limits.max_video_bytes:
            raise ValueError("scene-review video exceeds configured byte limits")
        task_output_dir = Path(self.limits.output_directory) / hashlib.sha256(
            task.task_id.encode("utf-8")
        ).hexdigest()[:24]
        result: SceneDetectionResult = self.detector(
            video_path, task_output_dir, max_scenes=self.limits.max_scenes,
            samples_per_scene=3,
        )
        image_uri = self.publisher.publish(
            local_path=result.contact_sheet_path, tenant_id=task.tenant_id,
            project_id=task.project_id, task_id=task.task_id,
        )
        context = {
            "project_id": task.project_id, "shot_ids": list(task.shot_ids),
            "asset_snapshot_id": task.asset_snapshot_id,
            "asset_snapshot_sha256": task.asset_snapshot_sha256,
            "scene_count": result.scene_count,
            "sampled_frame_count": len(result.frames),
        }
        review: ContinuityReview = review_contact_sheet(
            image_uri=image_uri, client=self.vlm_client, context=context,
            allowed_media_hosts=self.allowed_media_hosts,
        )
        return {
            "task_id": task.task_id, "tenant_id": task.tenant_id,
            "project_id": task.project_id, "scene_count": result.scene_count,
            "sampled_frame_count": len(result.frames),
            "contact_sheet_uri": image_uri, "review": review.model_dump(mode="json"),
        }
