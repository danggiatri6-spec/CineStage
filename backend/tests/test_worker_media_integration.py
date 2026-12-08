"""End-to-end worker -> provider media URL -> signed gateway integration."""
import base64
import hashlib
import json

from fastapi.testclient import TestClient

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetRecord, AssetReferenceImage, AssetVersion, ReferenceRole,
)
from cinestage.assets.media import LocalAssetMediaStore
from cinestage.assets.repository import LocalJsonAssetBibleRepository
from cinestage.director.compiler_models import AssetSnapshot
from cinestage.director.api import configure_asset_services, create_app
from cinestage.execution import ExecutionService, JobStore, MockGenerationProvider
from cinestage.execution.worker_media import (
    PUBLIC_URL_ENV, SIGNING_SECRET_ENV, TTL_ENV, configure_worker_media_resolver,
)


PNG = b"\x89PNG\r\n\x1a\nsigned-worker-integration-image"


def _approved_bible(digest, *, approved=True, revision=1):
    reference = AssetReferenceImage(
        reference_id=digest,
        asset_version_id="character-v1",
        role=ReferenceRole.IDENTITY,
        content_sha256=digest,
        approved=approved,
    )
    return AssetBible(
        project_id="project-1",
        bible_id="bible-1",
        revision=revision,
        assets=(AssetRecord(
            asset_id="asset-1",
            entity_id="character-1",
            kind=AssetKind.CHARACTER,
            canonical_name="Mina",
            versions=(AssetVersion(
                version_id="character-v1",
                version_number=1,
                approved=True,
                locked=True,
                reference_images=(reference,),
            ),),
            active_version_id="character-v1",
        ),),
    )


def _snapshot_sha256(bible):
    snapshot = AssetSnapshot.from_asset_bible(bible)
    canonical = json.dumps(
        snapshot.model_dump(mode="json", exclude_none=True),
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_worker_resolves_snapshot_media_and_provider_can_fetch_gateway(tmp_path):
    repository = LocalJsonAssetBibleRepository(tmp_path / "bibles")
    media_store = LocalAssetMediaStore(tmp_path / "media")
    stored = media_store.put_image(PNG, mime_type="image/png")
    bible = _approved_bible(stored.reference_id)
    repository.save(
        bible, tenant_id="tenant-1", project_id="project-1", expected_revision=0,
    )

    provider = MockGenerationProvider()
    execution = ExecutionService(JobStore(tmp_path / "jobs.sqlite"), {"mock": provider})
    execution.asset_bible_repository = repository
    signing_secret = b"worker-integration-secret-" + b"z" * 16
    configure_worker_media_resolver(
        execution,
        repository=repository,
        media_store=media_store,
        environ={
            PUBLIC_URL_ENV: "https://media.cinestage.test",
            SIGNING_SECRET_ENV: base64.b64encode(signing_secret).decode("ascii"),
            TTL_ENV: "180",
        },
    )

    prompt_package = {
        "asset_bindings": [{
            "entity_id": "character-1",
            "asset_id": "asset-1",
            "version_id": "character-v1",
            "asset_type": "character",
            "content_hash": None,
            "reference_images": [stored.reference_id],
        }],
        "task_parameters": {"reference_images": [stored.reference_id]},
        "asset_snapshot_id": "bible-1:r1",
        "asset_snapshot_version": "1",
        "asset_snapshot_sha256": _snapshot_sha256(bible),
    }
    from types import SimpleNamespace
    from cinestage.execution import ExecutionPrincipal

    revision = SimpleNamespace(
        revision_id="director-revision-1",
        status="approved",
        content_sha256="c" * 64,
        content={},
    )

    class RevisionStore:
        def get_revision(self, revision_id):
            assert revision_id == revision.revision_id
            return revision

        def verify_integrity(self, revision_id):
            return True

    revision_store = RevisionStore()
    principal = ExecutionPrincipal(
        user_id="worker-test-user",
        tenant_id="tenant-1",
        project_id="project-1",
        scopes=frozenset({"execution:create"}),
    )
    plan = {
        "plan": {
            "intent_revision_id": revision.revision_id,
            "intent_sha256": revision.content_sha256,
        },
        "compilation_blocked": False,
        "requires_director_review": False,
        "routes": [{
            "route": "video",
            "enabled": True,
            "prompt_package": {
                **prompt_package,
                "provider_id": "mock",
                "model_id": "mock-v1",
                "intent_revision_id": revision.revision_id,
                "intent_sha256": revision.content_sha256,
            },
        }],
    }
    approval = execution.issue_authorization(
        plan,
        revision_store=revision_store,
        revision_id=revision.revision_id,
        principal=principal,
        route="video",
    )
    job, created = execution.create_authorized_job(
        plan,
        revision_store=revision_store,
        revision_id=revision.revision_id,
        principal=principal,
        receipt=approval["receipt"],
        route="video",
        idempotency_key="worker-media-e2e",
    )
    assert created is True

    completed = execution.run_one("separate-worker-1")
    assert completed.job_id == job.job_id
    assert completed.status.value == "succeeded", completed.error

    submitted_package = provider.submissions["worker-media-e2e"]["prompt_package"]
    resolved = submitted_package["resolved_media"]
    assert len(resolved) == 1
    assert resolved[0]["reference_id"] == stored.reference_id
    assert resolved[0]["mime_type"] == "image/png"
    assert resolved[0]["content_sha256"] == stored.content_sha256
    assert "resolved_media" not in prompt_package  # immutable caller package was not mutated

    # The public API process independently constructs the same gateway resolver.
    app = create_app()
    configure_asset_services(
        app,
        repository=repository,
        media_store=media_store,
        provider_media_public_base_url="https://media.cinestage.test",
        provider_media_signing_secret=signing_secret,
        provider_media_ttl_seconds=180,
    )
    token = resolved[0]["uri"].rsplit("/", 1)[1]
    response = TestClient(app).get(f"/api/v1/assets/provider-media/{token}")
    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, no-store, max-age=0"

    # Revoking approval in a later Asset Bible revision invalidates the URL.
    revoked_bible = _approved_bible(stored.reference_id, approved=False, revision=2)
    repository.save(
        revoked_bible, tenant_id="tenant-1", project_id="project-1", expected_revision=1,
    )
    revoked_response = TestClient(app).get(f"/api/v1/assets/provider-media/{token}")
    assert revoked_response.status_code == 404
