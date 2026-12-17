from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from cinestage.assets.bible import AssetBible, AssetKind, AssetRecord, AssetReferenceImage, AssetVersion, ReferenceRole
from cinestage.assets.repository import AssetBibleConflictError, AssetBibleNotFoundError
from cinestage.assets.sqlite_repository import SQLiteAssetBibleRepository


def bible(revision=1, description="initial"):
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
                version_id="v1", version_number=1, description=description,
            ),),
            active_version_id="v1",
        ),),
    )


def test_sqlite_repository_round_trip_and_compare_and_swap(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    saved = repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert repository.get(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
    ) == saved

    updated = bible(revision=2, description="updated")
    repository.save(
        updated, tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    with pytest.raises(AssetBibleConflictError):
        repository.save(
            bible(revision=2, description="stale"), tenant_id="tenant-a",
            project_id="project-1", expected_revision=1,
        )
    assert repository.get(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
    ).assets[0].active_version.description == "updated"


def test_sqlite_repository_isolates_tenant_and_project(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    with pytest.raises(AssetBibleNotFoundError):
        repository.get(tenant_id="tenant-b", project_id="project-1", bible_id="bible-1")
    with pytest.raises(AssetBibleNotFoundError):
        repository.get(tenant_id="tenant-a", project_id="project-2", bible_id="bible-1")


def test_sqlite_repository_rejects_invalid_revision_contract(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    with pytest.raises(ValueError, match="increment exactly once"):
        repository.save(
            bible(revision=3), tenant_id="tenant-a",
            project_id="project-1", expected_revision=0,
        )
    with pytest.raises(ValueError, match="non-negative integer"):
        repository.save(
            bible(), tenant_id="tenant-a",
            project_id="project-1", expected_revision=True,
        )


def test_two_repository_instances_cannot_overwrite_same_revision(tmp_path):
    database = tmp_path / "assets.sqlite3"
    first = SQLiteAssetBibleRepository(database)
    second = SQLiteAssetBibleRepository(database)
    first.save(bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0)

    barrier = Barrier(2)

    def update(repository, description):
        current = repository.get(
            tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        )
        candidate = current.model_copy(update={
            "revision": current.revision + 1,
            "assets": (current.assets[0].model_copy(update={
                "versions": (current.assets[0].versions[0].model_copy(
                    update={"description": description}
                ),)
            }),),
        })
        barrier.wait(timeout=5)
        try:
            repository.save(
                candidate, tenant_id="tenant-a", project_id="project-1",
                expected_revision=current.revision,
            )
            return "saved"
        except AssetBibleConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(
            lambda args: update(*args),
            ((first, "writer-a"), (second, "writer-b")),
        ))

    assert sorted(outcomes) == ["conflict", "saved"]
    final = first.get(tenant_id="tenant-a", project_id="project-1", bible_id="bible-1")
    assert final.revision == 2
    assert final.assets[0].active_version.description in {"writer-a", "writer-b"}


def test_sqlite_repository_rejects_ephemeral_memory_database():
    with pytest.raises(ValueError, match="file-backed"):
        SQLiteAssetBibleRepository(":memory:")



def bible_with_reference(*, bible_id="bible-1", project_id="project-1", revision=1, digest="a" * 64):
    value = bible(revision=revision)
    reference = AssetReferenceImage(
        reference_id=digest,
        asset_version_id="v1",
        role=ReferenceRole.FRONT,
        content_sha256=digest,
    )
    asset = value.assets[0].model_copy(update={
        "versions": (value.assets[0].versions[0].model_copy(update={
            "reference_images": (reference,),
        }),),
    })
    return value.model_copy(update={"bible_id": bible_id, "project_id": project_id, "assets": (asset,)})


def test_media_reference_index_commits_atomically_with_bible_revision(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "a" * 64
    repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert not repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )

    with pytest.raises(AssetBibleConflictError):
        repository.save(
            bible_with_reference(revision=1, digest=digest),
            tenant_id="tenant-a", project_id="project-1", expected_revision=0,
        )
    assert not repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )

    repository.save(
        bible_with_reference(revision=2, digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    assert repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )
    assert repository.referenced_media_ids(
        tenant_id="tenant-a", project_id="project-1",
    ) == frozenset({digest})


def test_shared_media_digest_remains_referenced_until_all_bibles_drop_it(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "b" * 64
    repository.save(
        bible_with_reference(bible_id="bible-1", digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    repository.save(
        bible_with_reference(bible_id="bible-2", digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )

    repository.save(
        bible(revision=2).model_copy(update={"bible_id": "bible-1"}),
        tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    assert repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )

    repository.save(
        bible(revision=2).model_copy(update={"bible_id": "bible-2"}),
        tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    assert not repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )


def test_media_reference_index_isolated_by_tenant_and_project(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "c" * 64
    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert not repository.is_media_referenced(
        digest, tenant_id="tenant-b", project_id="project-1",
    )
    assert not repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-2",
    )



def test_global_media_reachability_accounts_for_cross_tenant_shared_digest(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "d" * 64
    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    repository.save(
        bible_with_reference(digest=digest, project_id="project-2"),
        tenant_id="tenant-b", project_id="project-2", expected_revision=0,
    )
    assert repository.is_media_referenced_anywhere(digest)

    repository.save(
        bible(revision=2),
        tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    assert not repository.is_media_referenced(
        digest, tenant_id="tenant-a", project_id="project-1",
    )
    assert repository.is_media_referenced_anywhere(digest)

    repository.save(
        bible(revision=2).model_copy(update={"project_id": "project-2"}),
        tenant_id="tenant-b", project_id="project-2", expected_revision=1,
    )
    assert not repository.is_media_referenced_anywhere(digest)



def test_media_reference_index_initialization_backfills_existing_bibles(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "e" * 64
    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    with sqlite3.connect(database) as db:
        db.execute("DELETE FROM asset_media_references")
        db.commit()

    migrated = SQLiteAssetBibleRepository(database)
    assert migrated.is_media_referenced_anywhere(digest)



def test_media_upload_intent_is_durable_idempotent_and_committed_with_bible_save(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "f" * 64
    fingerprint = "1" * 64
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="upload-001", request_fingerprint=fingerprint,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    assert repository.stage_media_upload(**args) == "staged"
    assert repository.stage_media_upload(**args) == "staged"
    assert repository.media_upload_state(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="upload-001",
    ) == "staged"

    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert repository.media_upload_state(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="upload-001",
    ) == "committed"
    assert repository.stage_media_upload(**args) == "committed"


def test_media_upload_idempotency_key_rejects_different_fingerprint(tmp_path):
    from cinestage.assets.repository import AssetBibleConflictError

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="upload-002", request_fingerprint="2" * 64,
        asset_id="asset-1", version_id="v1", reference_id="a" * 64,
        role="front", view=None,
    )
    repository.stage_media_upload(**args)
    with pytest.raises(AssetBibleConflictError, match="different upload request"):
        repository.stage_media_upload(**{**args, "request_fingerprint": "3" * 64})


def test_stale_bible_save_does_not_commit_staged_media_upload(tmp_path):
    from cinestage.assets.repository import AssetBibleConflictError

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "9" * 64
    repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="upload-003", request_fingerprint="4" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with pytest.raises(AssetBibleConflictError):
        repository.save(
            bible_with_reference(revision=1, digest=digest),
            tenant_id="tenant-a", project_id="project-1", expected_revision=0,
        )
    assert repository.media_upload_state(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="upload-003",
    ) == "staged"



def test_expired_upload_is_only_an_advisory_gc_candidate_after_grace(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "7" * 64
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="lease-expire", request_fingerprint="5" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='lease-expire'"
        )
        db.commit()

    assert repository.list_collectible_media_candidates(grace_seconds=3600) == []
    candidates = repository.list_collectible_media_candidates(grace_seconds=0)
    assert [item["reference_id"] for item in candidates] == [digest]
    assert repository.media_upload_state(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="lease-expire",
    ) == "staged"
    # Candidate discovery is deliberately non-destructive.
    assert repository.is_media_referenced_anywhere(digest) is False


def test_active_upload_lease_blocks_gc_candidate_for_shared_digest(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "8" * 64
    common = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    repository.stage_media_upload(
        **common, idempotency_key="expired", request_fingerprint="6" * 64,
    )
    repository.stage_media_upload(
        **common, idempotency_key="active", request_fingerprint="7" * 64,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired'"
        )
        db.commit()

    assert repository.list_collectible_media_candidates(grace_seconds=0) == []


def test_global_bible_reference_blocks_expired_upload_gc_candidate(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "6" * 64
    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-b", project_id="project-1", expected_revision=0,
    )
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="expired-but-shared", request_fingerprint="8" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired-but-shared'"
        )
        db.commit()

    assert repository.list_collectible_media_candidates(grace_seconds=0) == []



def test_gc_grace_period_uses_latest_expiry_for_all_staged_attempts(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "5" * 64
    common = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    repository.stage_media_upload(
        **common, idempotency_key="old-attempt", request_fingerprint="9" * 64,
    )
    repository.stage_media_upload(
        **common, idempotency_key="new-attempt", request_fingerprint="a" * 64,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-2 days'), "
            "expired_at=datetime('now', '-2 days') WHERE idempotency_key='old-attempt'"
        )
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='new-attempt'"
        )
        db.commit()

    assert repository.list_collectible_media_candidates(grace_seconds=3600) == []
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET expired_at=datetime('now', '-2 days') "
            "WHERE idempotency_key='new-attempt'"
        )
        db.commit()
    assert [item["reference_id"] for item in repository.list_collectible_media_candidates(grace_seconds=3600)] == [digest]


def test_gc_claim_is_exclusive_and_fences_new_uploads(tmp_path):
    import sqlite3
    from cinestage.assets.repository import AssetBibleConflictError

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "c" * 64
    common = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    repository.stage_media_upload(
        **common, idempotency_key="expired-claim", request_fingerprint="b" * 64,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired-claim'"
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="collector-1", grace_seconds=0,
    ) is True
    assert repository.claim_collectible_media_candidate(
        digest, claim_token="collector-2", grace_seconds=0,
    ) is False
    with pytest.raises(AssetBibleConflictError, match="reserved for garbage collection"):
        repository.stage_media_upload(
            **common, idempotency_key="new-upload", request_fingerprint="d" * 64,
        )
    assert repository.release_media_gc_claim(digest, claim_token="wrong-token") is False
    assert repository.release_media_gc_claim(digest, claim_token="collector-1") is True
    assert repository.stage_media_upload(
        **common, idempotency_key="new-upload", request_fingerprint="d" * 64,
    ) == "staged"


def test_gc_claim_fences_bible_reference_commit_until_released(tmp_path):
    import sqlite3
    from cinestage.assets.repository import AssetBibleConflictError

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "e" * 64
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="expired-reference", request_fingerprint="e" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired-reference'"
        )
        db.commit()
    assert repository.claim_collectible_media_candidate(
        digest, claim_token="collector", grace_seconds=0,
    ) is True

    with pytest.raises(AssetBibleConflictError, match="reserved for garbage collection"):
        repository.save(
            bible_with_reference(digest=digest),
            tenant_id="tenant-a", project_id="project-1", expected_revision=0,
        )
    assert not repository.is_media_referenced_anywhere(digest)

    assert repository.release_media_gc_claim(digest, claim_token="collector") is True
    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    assert repository.is_media_referenced_anywhere(digest)



def test_expired_gc_claim_can_be_reclaimed_and_old_token_cannot_release_new_claim(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "f" * 64
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="expired-claim-recovery", request_fingerprint="f" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired-claim-recovery'"
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="old-worker", grace_seconds=0, lease_seconds=30,
    ) is True
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_gc_claims SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE reference_id=?", (digest,),
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="new-worker", grace_seconds=0, lease_seconds=30,
    ) is True
    assert repository.release_media_gc_claim(digest, claim_token="old-worker") is False
    assert repository.release_media_gc_claim(digest, claim_token="new-worker") is True


def test_gc_claim_rejects_digest_with_global_bible_reference(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "a" * 64
    repository.save(
        bible_with_reference(digest=digest).model_copy(update={"project_id": "project-2"}),
        tenant_id="tenant-b", project_id="project-2", expected_revision=0,
    )
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="expired-shared-claim", request_fingerprint="a" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired-shared-claim'"
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="collector", grace_seconds=0,
    ) is False



def test_gc_claim_renewal_requires_current_unexpired_owner(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = "7" * 64
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="expired-renewal", request_fingerprint="7" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE idempotency_key='expired-renewal'"
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="renewable-worker", grace_seconds=0, lease_seconds=30,
    ) is True
    assert repository.renew_media_gc_claim(
        digest, claim_token="renewable-worker", lease_seconds=60,
    ) is True
    assert repository.renew_media_gc_claim(
        digest, claim_token="other-worker", lease_seconds=60,
    ) is False

    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE asset_media_gc_claims SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE reference_id=?", (digest,),
        )
        db.commit()

    # An expired owner cannot mutate the claim, even before another worker reclaims it.
    assert repository.release_media_gc_claim(
        digest, claim_token="renewable-worker",
    ) is False
    assert repository.renew_media_gc_claim(
        digest, claim_token="renewable-worker", lease_seconds=60,
    ) is False



def test_expired_upload_retry_allocates_new_attempt_and_monotonic_fence(tmp_path):
    import sqlite3

    database = tmp_path / "assets.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="attempt-retry", request_fingerprint="c" * 64,
        asset_id="asset-1", version_id="v1", reference_id="e" * 64,
        role="front", view=None,
    )
    assert repository.stage_media_upload(**args) == "staged"
    first = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="attempt-retry",
    )
    assert first is not None
    assert first["attempt_id"]
    assert first["fencing_generation"] == 1

    with sqlite3.connect(database) as db:
        db.execute("""
            UPDATE asset_media_uploads
            SET lease_expires_at=datetime('now', '-1 second')
            WHERE idempotency_key='attempt-retry'
        """)
        db.commit()

    assert repository.stage_media_upload(**args) == "staged"
    second = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="attempt-retry",
    )
    assert second is not None
    assert second["attempt_id"] != first["attempt_id"]
    assert second["fencing_generation"] == first["fencing_generation"] + 1
    assert second["lease_expires_at"] is not None


def test_live_upload_retry_keeps_same_attempt_identity(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="live-attempt", request_fingerprint="d" * 64,
        asset_id="asset-1", version_id="v1", reference_id="d" * 64,
        role="front", view=None,
    )
    repository.stage_media_upload(**args)
    first = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="live-attempt",
    )
    repository.stage_media_upload(**args)
    second = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="live-attempt",
    )
    assert first["attempt_id"] == second["attempt_id"]
    assert first["fencing_generation"] == second["fencing_generation"]



def test_upload_attempt_validator_rejects_superseded_generation(tmp_path):
    from cinestage.assets.repository import AssetBibleConflictError

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="fenced-attempt", request_fingerprint="a" * 64,
        asset_id="asset-1", version_id="v1", reference_id="b" * 64,
        role="front", view=None,
    )
    repository.stage_media_upload(**args)
    first = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="fenced-attempt",
    )
    repository.validate_media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="fenced-attempt", attempt_id=first["attempt_id"],
        fencing_generation=first["fencing_generation"], reference_id="b" * 64,
    )

    import sqlite3
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second') WHERE idempotency_key=?",
            ("fenced-attempt",),
        )
        db.commit()
    repository.stage_media_upload(**args)
    second = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="fenced-attempt",
    )
    assert second["fencing_generation"] > first["fencing_generation"]
    with pytest.raises(AssetBibleConflictError, match="stale, expired"):
        repository.validate_media_upload_attempt(
            tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
            idempotency_key="fenced-attempt", attempt_id=first["attempt_id"],
            fencing_generation=first["fencing_generation"], reference_id="b" * 64,
        )


def test_bible_save_commits_only_the_exact_upload_attempt(tmp_path):
    from cinestage.assets.repository import AssetBibleConflictError

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "c" * 64
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="exact-commit", request_fingerprint="b" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    repository.stage_media_upload(**args)
    attempt = repository.media_upload_attempt(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="exact-commit",
    )
    repository.save(
        bible_with_reference(digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=0,
        media_upload_attempt={**attempt, "idempotency_key": "exact-commit"},
    )
    assert repository.media_upload_state(
        tenant_id="tenant-a", project_id="project-1",
        bible_id="bible-1", idempotency_key="exact-commit",
    ) == "committed"
    with pytest.raises(AssetBibleConflictError, match="superseded or expired"):
        repository.save(
            bible_with_reference(digest=digest, revision=2),
            tenant_id="tenant-a", project_id="project-1", expected_revision=1,
            media_upload_attempt={**attempt, "idempotency_key": "exact-commit"},
        )



def test_gc_delete_authorization_rechecks_global_references_and_live_attempts(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "d" * 64
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-gc",
        idempotency_key="gc-candidate", request_fingerprint="e" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    repository.stage_media_upload(**args)
    repository.save(
        bible().model_copy(update={"project_id": "project-b"}), tenant_id="tenant-b",
        project_id="project-b", expected_revision=0,
    )
    import sqlite3
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second'), expired_at=datetime('now', '-1 second') WHERE idempotency_key=?",
            ("gc-candidate",),
        )
        db.commit()
    token = "collector-token"
    assert repository.claim_collectible_media_candidate(
        digest, claim_token=token, grace_seconds=0,
    )
    assert repository.authorize_media_gc_delete(
        digest, claim_token=token, grace_seconds=0,
    )

    # Simulate a legacy/out-of-band ledger mutation after claim acquisition.
    # Normal repository writers reject this while a live GC claim exists.
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "INSERT INTO asset_media_references (tenant_id, project_id, bible_id, reference_id) VALUES (?, ?, ?, ?)",
            ("tenant-b", "project-b", "bible-1", digest),
        )
        db.commit()
    assert not repository.authorize_media_gc_delete(
        digest, claim_token=token, grace_seconds=0,
    )


def test_gc_delete_authorization_requires_exact_live_claim_and_expired_upload(tmp_path):
    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "e" * 64
    args = dict(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-gc",
        idempotency_key="gc-candidate-2", request_fingerprint="f" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    repository.stage_media_upload(**args)
    import sqlite3
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second'), expired_at=datetime('now', '-1 second') WHERE idempotency_key=?",
            ("gc-candidate-2",),
        )
        db.commit()
    assert repository.claim_collectible_media_candidate(
        digest, claim_token="gc-owner", grace_seconds=0,
    )
    assert not repository.authorize_media_gc_delete(
        digest, claim_token="not-owner", grace_seconds=0,
    )
    assert repository.authorize_media_gc_delete(
        digest, claim_token="gc-owner", grace_seconds=0,
    )


def test_gc_deletion_receipt_requires_live_owner_and_suppresses_recollection(tmp_path):
    import sqlite3

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "a" * 64
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-gc",
        idempotency_key="gc-receipt", request_fingerprint="b" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second'), "
            "expired_at=datetime('now', '-1 second') WHERE idempotency_key='gc-receipt'"
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="receipt-owner", grace_seconds=0,
    )
    assert repository.complete_media_gc_deletion(
        digest, claim_token="wrong-owner", size_bytes=123, device=1, inode=2,
    ) is False
    assert repository.complete_media_gc_deletion(
        digest, claim_token="receipt-owner", size_bytes=123, device=1, inode=2,
    ) is True
    assert repository.release_media_gc_claim(
        digest, claim_token="receipt-owner",
    ) is False

    with sqlite3.connect(repository.database) as db:
        receipt = db.execute(
            "SELECT claim_token, size_bytes, device, inode FROM asset_media_gc_deletions "
            "WHERE reference_id=?", (digest,),
        ).fetchone()
    assert receipt == ("receipt-owner", 123, 1, 2)
    assert repository.list_collectible_media_candidates(grace_seconds=0) == []


def test_new_upload_intent_clears_old_gc_deletion_receipt_transactionally(tmp_path):
    import sqlite3

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    digest = "c" * 64
    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-gc",
        idempotency_key="gc-receipt-old", request_fingerprint="d" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second'), "
            "expired_at=datetime('now', '-1 second') WHERE idempotency_key='gc-receipt-old'"
        )
        db.commit()
    assert repository.claim_collectible_media_candidate(
        digest, claim_token="receipt-owner", grace_seconds=0,
    )
    assert repository.complete_media_gc_deletion(
        digest, claim_token="receipt-owner", size_bytes=10, device=1, inode=2,
    )

    repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-gc",
        idempotency_key="gc-receipt-new", request_fingerprint="e" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(repository.database) as db:
        receipt = db.execute(
            "SELECT 1 FROM asset_media_gc_deletions WHERE reference_id=?", (digest,),
        ).fetchone()
    assert receipt is None


def _stage_expired_gc_candidate(repository, tmp_path, digest, key):
    import sqlite3

    repository.stage_media_upload(
        tenant_id="tenant-gc", project_id="project-gc", bible_id="bible-gc",
        idempotency_key=key, request_fingerprint=("f" if key.endswith("1") else "e") * 64,
        asset_id="asset-gc", version_id="v1", reference_id=digest,
        role="front", view=None,
    )
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second'), "
            "expired_at=datetime('now', '-1 second') WHERE idempotency_key=?", (key,),
        )
        db.commit()


def test_expired_gc_claim_token_cannot_authorize_or_complete_after_reclaim(tmp_path):
    import hashlib
    import sqlite3

    repository = SQLiteAssetBibleRepository(tmp_path / "assets-gc-claim-reclaim.sqlite3")
    data = b"claim-reclaim-fixture"
    digest = hashlib.sha256(data).hexdigest()
    _stage_expired_gc_candidate(repository, tmp_path, digest, "gc-claim-reclaim")

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="old-collector-token", grace_seconds=0, lease_seconds=30,
    ) is True
    with sqlite3.connect(repository.database) as db:
        db.execute(
            "UPDATE asset_media_gc_claims SET lease_expires_at=datetime('now', '-1 second') "
            "WHERE reference_id=? AND claim_token=?",
            (digest, "old-collector-token"),
        )
        db.commit()

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="new-collector-token", grace_seconds=0, lease_seconds=30,
    ) is True
    assert repository.authorize_media_gc_delete(
        digest, claim_token="old-collector-token", grace_seconds=0,
    ) is False
    assert repository.complete_media_gc_deletion(
        digest, claim_token="old-collector-token", size_bytes=0, device=0, inode=0,
    ) is False
    assert repository.release_media_gc_claim(
        digest, claim_token="old-collector-token",
    ) is False

    assert repository.authorize_media_gc_delete(
        digest, claim_token="new-collector-token", grace_seconds=0,
    ) is True
    assert repository.complete_media_gc_deletion(
        digest, claim_token="new-collector-token", size_bytes=0, device=0, inode=0,
    ) is True


def test_explicit_media_gc_collector_dry_run_and_delete(tmp_path):
    import hashlib

    from cinestage.assets.media import LocalAssetMediaStore
    from cinestage.assets.media_gc import MediaGarbageCollector

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    store = LocalAssetMediaStore(tmp_path / "media")
    data = b"\x89PNG\r\n\x1a\ncollector-fixture"
    digest = hashlib.sha256(data).hexdigest()
    _stage_expired_gc_candidate(repository, tmp_path, digest, "gc-run-1")
    store.put_image(data, mime_type="image/png")
    collector = MediaGarbageCollector(repository, store, grace_seconds=0)

    assert collector.collect_one(digest, dry_run=True).status == "would_collect"
    assert store.exists(digest) is True
    result = collector.collect_one(digest)
    assert result.status == "deleted_or_reconciled"
    assert result.receipt_written is True
    assert store.exists(digest) is False
    assert collector.collect_one(digest).status == "not_eligible"


def test_asset_bible_save_rejects_reference_after_media_gc_receipt(tmp_path):
    import hashlib

    from cinestage.assets.media import LocalAssetMediaStore
    from cinestage.assets.media_gc import MediaGarbageCollector

    repository = SQLiteAssetBibleRepository(tmp_path / "assets-gc-receipt-save.sqlite3")
    repository.save(
        bible(), tenant_id="tenant-a", project_id="project-1", expected_revision=0,
    )
    store = LocalAssetMediaStore(tmp_path / "media-gc-receipt-save")
    data = b"\x89PNG\r\n\x1a\ngc-receipt-save-guard"
    digest = hashlib.sha256(data).hexdigest()
    _stage_expired_gc_candidate(repository, tmp_path, digest, "gc-run-receipt-save")
    store.put_image(data, mime_type="image/png")

    result = MediaGarbageCollector(repository, store, grace_seconds=0).collect_one(digest)
    assert result.status == "deleted_or_reconciled"
    assert result.receipt_written is True
    assert store.exists(digest) is False

    with pytest.raises(AssetBibleConflictError, match="completed garbage-collection receipt"):
        repository.save(
            bible_with_reference(revision=2, digest=digest),
            tenant_id="tenant-a", project_id="project-1", expected_revision=1,
        )

    current = repository.get(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
    )
    assert current.revision == 1
    assert not repository.is_media_referenced_anywhere(digest)

    # A genuinely fresh upload intent clears the receipt, republishes bytes,
    # and permits the matching reference to be committed again.
    assert repository.stage_media_upload(
        tenant_id="tenant-a", project_id="project-1", bible_id="bible-1",
        idempotency_key="fresh-after-gc", request_fingerprint="c" * 64,
        asset_id="asset-1", version_id="v1", reference_id=digest,
        role="front", view=None, lease_seconds=60,
    ) == "staged"
    store.put_image(data, mime_type="image/png")
    restored = repository.save(
        bible_with_reference(revision=2, digest=digest),
        tenant_id="tenant-a", project_id="project-1", expected_revision=1,
    )
    assert restored.revision == 2
    assert repository.is_media_referenced_anywhere(digest)


def test_explicit_media_gc_collector_reconciles_unlink_before_receipt_crash(tmp_path):
    import hashlib

    from cinestage.assets.media import LocalAssetMediaStore
    from cinestage.assets.media_gc import MediaGarbageCollector

    repository = SQLiteAssetBibleRepository(tmp_path / "assets.sqlite3")
    store = LocalAssetMediaStore(tmp_path / "media")
    data = b"\x89PNG\r\n\x1a\ncrash-recovery-fixture"
    digest = hashlib.sha256(data).hexdigest()
    _stage_expired_gc_candidate(repository, tmp_path, digest, "gc-run-2")
    store.put_image(data, mime_type="image/png")
    path = tmp_path / "media" / digest[:2] / digest[2:4] / digest
    path.unlink()  # Simulate unlink+directory-fsync before the receipt transaction.
    collector = MediaGarbageCollector(repository, store, grace_seconds=0)

    result = collector.collect_one(digest)
    assert result.status == "deleted_or_reconciled"
    assert result.receipt_written is True
    assert collector.collect_one(digest).status == "not_eligible"



def _gc_race_writer_process(database, media_root, data, attempt, checked, release, result_queue):
    import hashlib

    from cinestage.assets.media import LocalAssetMediaStore
    from cinestage.assets.sqlite_repository import SQLiteAssetBibleRepository

    repository = SQLiteAssetBibleRepository(database)
    store = LocalAssetMediaStore(media_root)
    digest = hashlib.sha256(data).hexdigest()

    def publication_check(value):
        repository.validate_media_upload_attempt(
            tenant_id="tenant-race", project_id="project-race", bible_id="bible-race",
            idempotency_key="race-upload", attempt_id=attempt["attempt_id"],
            fencing_generation=attempt["fencing_generation"], reference_id=value,
        )
        checked.set()
        if not release.wait(15):
            raise TimeoutError("writer release was not signalled")

    try:
        stored = store.put_image(data, mime_type="image/png", publication_check=publication_check)
        result_queue.put(("published", stored.reference_id == digest))
    except Exception as exc:
        result_queue.put(("error", repr(exc)))


def _gc_race_collector_process(database, media_root, digest, started, result_queue):
    from cinestage.assets.media import LocalAssetMediaStore
    from cinestage.assets.sqlite_repository import SQLiteAssetBibleRepository

    repository = SQLiteAssetBibleRepository(database)
    store = LocalAssetMediaStore(media_root)
    started.set()
    try:
        deleted = store.delete_image_if_authorized(
            digest,
            deletion_check=lambda value: repository.authorize_media_gc_delete(
                value, claim_token="race-collector-token", grace_seconds=0,
            ),
            deletion_complete=lambda value, size, device, inode:
                repository.complete_media_gc_deletion(
                    value, claim_token="race-collector-token",
                    size_bytes=size, device=device, inode=inode,
                ),
        )
        result_queue.put(("deleted", deleted))
    except Exception as exc:
        result_queue.put(("error", repr(exc)))


def test_independent_process_writer_then_gc_reauthorizes_after_writer_lock_release(tmp_path):
    import hashlib
    import multiprocessing
    import sqlite3

    from cinestage.assets.media import LocalAssetMediaStore

    database = tmp_path / "assets-race.sqlite3"
    media_root = tmp_path / "media-race"
    repository = SQLiteAssetBibleRepository(database)
    store = LocalAssetMediaStore(media_root)
    data = b"\x89PNG\r\n\x1a\nrace-writer-fixture"
    digest = hashlib.sha256(data).hexdigest()
    repository.stage_media_upload(
        tenant_id="tenant-race", project_id="project-race", bible_id="bible-race",
        idempotency_key="race-upload", request_fingerprint="a" * 64,
        asset_id="asset-race", version_id="v1", reference_id=digest,
        role="front", view=None, lease_seconds=60,
    )
    with sqlite3.connect(database) as db:
        row = db.execute(
            "SELECT attempt_id, fencing_generation FROM asset_media_uploads WHERE idempotency_key='race-upload'"
        ).fetchone()
    attempt = {"attempt_id": row[0], "fencing_generation": row[1]}

    context = multiprocessing.get_context("spawn")
    checked, release, collector_started = context.Event(), context.Event(), context.Event()
    writer_result, collector_result = context.Queue(), context.Queue()
    writer = context.Process(
        target=_gc_race_writer_process,
        args=(str(database), str(media_root), data, attempt, checked, release, writer_result),
    )
    collector = None
    writer.start()
    try:
        assert checked.wait(10), "writer did not validate and pause under the digest lock"
        # Expire the already-validated attempt while the writer is paused in
        # its critical section. GC may claim it, but cannot pass the same lock.
        with sqlite3.connect(database) as db:
            db.execute(
                "UPDATE asset_media_uploads SET lease_expires_at=datetime('now', '-1 second'), "
                "expired_at=datetime('now', '-1 second') WHERE idempotency_key='race-upload'"
            )
            db.commit()
        assert repository.claim_collectible_media_candidate(
            digest, claim_token="race-collector-token", grace_seconds=0,
        ) is True
        collector = context.Process(
            target=_gc_race_collector_process,
            args=(str(database), str(media_root), digest, collector_started, collector_result),
        )
        collector.start()
        assert collector_started.wait(10)
        release.set()
        writer.join(15)
        collector.join(15)
        assert not writer.is_alive()
        assert not collector.is_alive()
        assert writer.exitcode == 0
        assert collector.exitcode == 0
        assert writer_result.get(timeout=3) == ("published", True)
        assert collector_result.get(timeout=3) == ("deleted", True)
        assert store.exists(digest) is False
        assert repository.is_media_referenced_anywhere(digest) is False
        with sqlite3.connect(database) as db:
            receipt = db.execute(
                "SELECT size_bytes FROM asset_media_gc_deletions WHERE reference_id=?", (digest,)
            ).fetchone()
        assert receipt == (len(data),)
    finally:
        release.set()
        if writer.is_alive():
            writer.terminate()
            writer.join(5)
        if collector is not None and collector.is_alive():
            collector.terminate()
            collector.join(5)


def test_exact_media_gc_candidate_lookup_is_independent_of_preview_limit(tmp_path):
    import hashlib

    repository = SQLiteAssetBibleRepository(tmp_path / "assets-exact-gc.sqlite3")
    digest = hashlib.sha256(b"exact-gc-candidate").hexdigest()
    _stage_expired_gc_candidate(repository, tmp_path, digest, "exact-gc-lookup-1")

    assert repository.is_collectible_media_candidate(digest, grace_seconds=0) is True
    assert repository.is_collectible_media_candidate("0" * 64, grace_seconds=0) is False
    with pytest.raises(ValueError, match="reference_id"):
        repository.is_collectible_media_candidate("../invalid", grace_seconds=0)


def _gc_claimed_writer_process(database, digest, result_queue):
    from cinestage.assets.repository import AssetBibleConflictError
    from cinestage.assets.sqlite_repository import SQLiteAssetBibleRepository

    repository = SQLiteAssetBibleRepository(database)
    try:
        repository.stage_media_upload(
            tenant_id="tenant-race", project_id="project-race", bible_id="bible-race",
            idempotency_key="race-upload-after-claim", request_fingerprint="b" * 64,
            asset_id="asset-race-new", version_id="v2", reference_id=digest,
            role="front", view=None, lease_seconds=60,
        )
        result_queue.put(("staged", True))
    except AssetBibleConflictError as exc:
        result_queue.put(("rejected", "reserved for garbage collection" in str(exc)))


def test_independent_process_writer_is_fenced_when_gc_claim_exists_first(tmp_path):
    import hashlib
    import multiprocessing

    database = tmp_path / "assets-claim-first.sqlite3"
    repository = SQLiteAssetBibleRepository(database)
    digest = hashlib.sha256(b"gc-claim-wins-before-writer").hexdigest()
    _stage_expired_gc_candidate(repository, tmp_path, digest, "claim-first-seed")

    assert repository.claim_collectible_media_candidate(
        digest, claim_token="claim-first-token", grace_seconds=0,
    ) is True

    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue()
    writer = context.Process(
        target=_gc_claimed_writer_process,
        args=(str(database), digest, result_queue),
    )
    writer.start()
    writer.join(15)
    assert not writer.is_alive()
    assert writer.exitcode == 0
    assert result_queue.get(timeout=3) == ("rejected", True)

    # Once the exact claim is released, a fresh upload intent may proceed.
    assert repository.release_media_gc_claim(
        digest, claim_token="claim-first-token",
    ) is True
    assert repository.stage_media_upload(
        tenant_id="tenant-race", project_id="project-race", bible_id="bible-race",
        idempotency_key="race-upload-after-claim", request_fingerprint="b" * 64,
        asset_id="asset-race-new", version_id="v2", reference_id=digest,
        role="front", view=None, lease_seconds=60,
    ) == "staged"
