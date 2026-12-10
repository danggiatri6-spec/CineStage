from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from cinestage.execution.media_resolver import ProviderMediaReference
from cinestage.execution.models import ExecutionJob, JobStatus
from cinestage.execution.service import ExecutionRejectedError, ExecutionService


HASH_A = "a" * 64
HASH_B = "b" * 64


class FakeMediaResolver:
    def __init__(self, *, mismatched_hash: bool = False):
        self.calls = []
        self.mismatched_hash = mismatched_hash

    def resolve(self, *, reference_id, tenant_id, project_id,
                asset_snapshot_id, asset_snapshot_version, asset_snapshot_sha256):
        self.calls.append(reference_id)
        digest = HASH_B if self.mismatched_hash else reference_id
        return ProviderMediaReference(
            reference_id=reference_id,
            uri=f"https://media.example/{reference_id}.png",
            mime_type="image/png",
            content_sha256=digest,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )


def _manifest(shot_id: str, asset_id: str, digest: str) -> dict:
    return {
        "schema_version": 1,
        "project_id": "project-1",
        "episode_id": "episode-1",
        "shot_id": shot_id,
        "duration_seconds": 2,
        "prompt": f"Shot {shot_id}",
        "references": [{
            "asset_id": asset_id,
            "role": "character",
            "content_sha256": digest,
            "uri": "https://asset-bible.example/reference.png",
            "actor_id": "actor-1",
            "version_id": "version-1",
        }],
        "camera": {"frame_rate": 24, "aspect_ratio": "16:9"},
        "motion": {"strength": 1},
        "required_controls": [],
    }


def _job(package: dict) -> ExecutionJob:
    now = datetime.now(timezone.utc)
    return ExecutionJob(
        job_id="job-1", tenant_id="tenant-1", project_id="project-1",
        idempotency_key="idem-1", route="video", provider_id="mock",
        model_id="mock-v1", status=JobStatus.RUNNING,
        input_sha256="c" * 64,
        input_snapshot={
            "prompt_package": package,
            "asset_context": {"tenant_id": "tenant-1", "project_id": "project-1"},
        },
        created_at=now, updated_at=now,
    )


def test_shot_manifests_resolve_and_attach_media_to_exact_shots():
    resolver = FakeMediaResolver()
    service = ExecutionService(store=None, providers={}, media_resolver=resolver)
    package = {
        "asset_snapshot_id": "bible-1:r3",
        "asset_snapshot_version": "3",
        "asset_snapshot_sha256": "d" * 64,
        "shot_control_manifests": [
            _manifest("shot-1", "character-asset-1", HASH_A),
            _manifest("shot-2", "character-asset-1", HASH_A),
            _manifest("shot-3", "character-asset-2", HASH_B),
        ],
    }

    assert service._reference_ids(package) == (HASH_A, HASH_B)
    resolved = service._resolve_provider_media(_job(package))

    assert resolver.calls == [HASH_A, HASH_B]
    shots = resolved["shot_control_manifests"]
    assert [shot["shot_id"] for shot in shots] == ["shot-1", "shot-2", "shot-3"]
    assert shots[0]["resolved_references"][0]["provider_media"]["reference_id"] == HASH_A
    assert shots[1]["resolved_references"][0]["provider_media"]["uri"] == f"https://media.example/{HASH_A}.png"
    assert shots[2]["resolved_references"][0]["provider_media"]["reference_id"] == HASH_B
    assert len(resolved["resolved_media"]) == 2


def test_legacy_global_references_and_shot_references_are_deduplicated():
    service = ExecutionService(store=None, providers={})
    package = {
        "asset_bindings": [{"reference_images": [HASH_A]}],
        "shot_control_manifests": [_manifest("shot-1", "character-asset-1", HASH_A)],
    }
    assert service._reference_ids(package) == (HASH_A,)


def test_shot_manifest_rejects_malformed_or_duplicate_shot_ids():
    service = ExecutionService(store=None, providers={})
    malformed = {"shot_control_manifests": [{"shot_id": "missing-required-fields"}]}
    with pytest.raises(ExecutionRejectedError, match="invalid shot control manifest"):
        service._reference_ids(malformed)

    duplicate = {"shot_control_manifests": [
        _manifest("shot-1", "character-asset-1", HASH_A),
        _manifest("shot-1", "character-asset-2", HASH_B),
    ]}
    with pytest.raises(ExecutionRejectedError, match="IDs must be unique"):
        service._reference_ids(duplicate)


def test_provider_media_hash_must_match_pinned_shot_reference():
    resolver = FakeMediaResolver(mismatched_hash=True)
    service = ExecutionService(store=None, providers={}, media_resolver=resolver)
    package = {
        "asset_snapshot_id": "bible-1:r3",
        "asset_snapshot_version": "3",
        "asset_snapshot_sha256": "d" * 64,
        "shot_control_manifests": [_manifest("shot-1", "character-asset-1", HASH_A)],
    }
    with pytest.raises(ExecutionRejectedError, match="does not match the pinned reference ID"):
        service._resolve_provider_media(_job(package))
