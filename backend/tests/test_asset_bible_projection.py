import hashlib
from pydantic import ValidationError
import pytest

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetLock, AssetRecord, AssetReferenceImage,
    AssetVersion, ReferenceRole,
)
from cinestage.director.compiler_models import AssetSnapshot


def make_asset(*, asset_id, entity_id, kind, version_id, reference_approved=True):
    digest = hashlib.sha256(version_id.encode("utf-8")).hexdigest()
    return AssetRecord(
        asset_id=asset_id,
        entity_id=entity_id,
        kind=kind,
        canonical_name=entity_id.title(),
        description=f"{entity_id} description",
        locks=AssetLock(identity=True, continuity=True),
        versions=(AssetVersion(
            version_id=version_id,
            version_number=1,
            description=f"{version_id} description",
            content_sha256=digest,
            approved=True,
            locked=True,
            reference_images=(
                AssetReferenceImage(
                    reference_id=digest,
                    asset_version_id=version_id,
                    role=ReferenceRole.IDENTITY,
                    content_sha256=digest,
                    approved=reference_approved,
                ),
            ),
        ),),
        active_version_id=version_id,
    )


def test_asset_bible_projects_only_approved_active_references():
    bible = AssetBible(
        project_id="project-1",
        bible_id="bible-1",
        revision=3,
        assets=(
            make_asset(
                asset_id="asset-character",
                entity_id="alice",
                kind=AssetKind.CHARACTER,
                version_id="alice-v2",
            ),
            make_asset(
                asset_id="asset-set",
                entity_id="living-room",
                kind=AssetKind.ENVIRONMENT,
                version_id="set-v1",
                reference_approved=False,
            ),
        ),
    )

    snapshot = AssetSnapshot.from_asset_bible(bible)

    assert snapshot.snapshot_id == "bible-1:r3"
    assert snapshot.version == "3"
    assert snapshot.environment_asset_id == "living-room"
    alice = next(item for item in snapshot.assets if item.entity_id == "alice")
    room = next(item for item in snapshot.assets if item.entity_id == "living-room")
    assert alice.version_id == "alice-v2"
    assert alice.reference_images == (hashlib.sha256(b"alice-v2").hexdigest(),)
    assert room.reference_images == ()
    assert alice.content_hash == hashlib.sha256(b"alice-v2").hexdigest()
    assert snapshot.metadata == {"project_id": "project-1", "bible_id": "bible-1"}


def test_asset_bible_projection_fails_closed_for_unapproved_active_version():
    asset = make_asset(
        asset_id="asset-character",
        entity_id="alice",
        kind=AssetKind.CHARACTER,
        version_id="alice-v1",
    ).model_copy(update={
        "versions": (make_asset(
            asset_id="asset-character",
            entity_id="alice",
            kind=AssetKind.CHARACTER,
            version_id="alice-v1",
        ).versions[0].model_copy(update={"approved": False}),),
    })
    bible = AssetBible(project_id="p1", bible_id="b1", assets=(asset,))
    with pytest.raises(ValueError, match="not approved"):
        AssetSnapshot.from_asset_bible(bible)


def test_asset_bible_projection_requires_explicit_environment_when_multiple_exist():
    bible = AssetBible(
        project_id="p1",
        bible_id="b1",
        assets=(
            make_asset(asset_id="env-1", entity_id="room-a", kind=AssetKind.ENVIRONMENT, version_id="room-a-v1"),
            make_asset(asset_id="env-2", entity_id="room-b", kind=AssetKind.ENVIRONMENT, version_id="room-b-v1"),
        ),
    )
    with pytest.raises(ValueError, match="multiple environment assets"):
        AssetSnapshot.from_asset_bible(bible)
