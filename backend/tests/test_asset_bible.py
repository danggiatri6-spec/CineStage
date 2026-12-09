import pytest
from pydantic import ValidationError

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetLock, AssetRecord, AssetRelationship,
    AssetRelationshipKind, AssetVersion, AssetReferenceImage, ReferenceRole,
)


def character(version_id="char-v1", approved=True, locked=True, entity_id="character-1", asset_id="asset-char"):
    return AssetRecord(
        asset_id=asset_id,
        entity_id=entity_id,
        kind=AssetKind.CHARACTER,
        canonical_name="Mina",
        locks=AssetLock(identity=True, continuity=True),
        versions=(AssetVersion(
            version_id=version_id,
            version_number=1,
            approved=approved,
            locked=locked,
            reference_images=(AssetReferenceImage(
                reference_id="ref-front",
                asset_version_id=version_id,
                role=ReferenceRole.FRONT,
                content_sha256="a" * 64,
                approved=True,
            ),),
        ),),
        active_version_id=version_id,
    )


def test_bible_requires_unique_assets_and_entities():
    with pytest.raises(ValidationError, match="asset_id values must be unique"):
        AssetBible(
            project_id="p1", bible_id="b1",
            assets=(character(), character()),
        )


def test_bible_rejects_relationships_to_unknown_entities():
    with pytest.raises(ValidationError, match="target_entity_id is unknown"):
        AssetBible(
            project_id="p1", bible_id="b1",
            assets=(character(),),
            relationships=(AssetRelationship(
                relationship_id="r1",
                source_entity_id="character-1",
                target_entity_id="missing",
                kind=AssetRelationshipKind.WEARS,
            ),),
        )


def test_active_version_must_belong_to_asset():
    with pytest.raises(ValidationError, match="active_version_id"):
        AssetRecord(
            asset_id="a1", entity_id="e1", kind=AssetKind.PROP,
            canonical_name="Cup", active_version_id="missing",
        )


def test_reference_images_must_bind_to_containing_version():
    with pytest.raises(ValidationError, match="must belong"):
        AssetVersion(
            version_id="v1", version_number=1,
            reference_images=(AssetReferenceImage(
                reference_id="r1", asset_version_id="v2",
                role=ReferenceRole.IDENTITY,
            ),),
        )


def test_generation_readiness_requires_approved_and_locked_active_version():
    bible = AssetBible(project_id="p1", bible_id="b1", assets=(character(),))
    bible.require_generation_ready()

    unlocked = AssetBible(
        project_id="p1", bible_id="b1",
        assets=(character(locked=False),),
    )
    with pytest.raises(ValueError, match="not locked"):
        unlocked.require_generation_ready()


def test_unapproved_version_is_not_generation_ready():
    bible = AssetBible(
        project_id="p1", bible_id="b1",
        assets=(character(approved=False),),
    )
    with pytest.raises(ValueError, match="not approved"):
        bible.require_generation_ready()


def test_approved_active_assets_excludes_unapproved_versions():
    bible = AssetBible(
        project_id="p1", bible_id="b1",
        assets=(character(), character(version_id="char-v2", approved=False, entity_id="character-2", asset_id="asset-char-2")),
    )
    assert len(bible.approved_active_assets()) == 1



def test_approved_reference_image_requires_content_hash():
    with pytest.raises(ValidationError, match="approved reference images require"):
        AssetReferenceImage(
            reference_id="ref-no-hash", asset_version_id="v1",
            role=ReferenceRole.IDENTITY, approved=True,
        )


def test_approved_reference_image_rejects_malformed_content_hash():
    with pytest.raises(ValidationError, match="valid lowercase SHA-256"):
        AssetReferenceImage(
            reference_id="ref-bad-hash", asset_version_id="v1",
            role=ReferenceRole.IDENTITY, content_sha256="not-a-hash", approved=True,
        )


def test_unapproved_reference_may_be_pending_hash_but_not_malformed():
    pending = AssetReferenceImage(
        reference_id="ref-pending", asset_version_id="v1",
        role=ReferenceRole.IDENTITY, approved=False,
    )
    assert pending.content_sha256 is None
    with pytest.raises(ValidationError, match="64 lowercase hexadecimal"):
        AssetReferenceImage(
            reference_id="ref-bad-pending", asset_version_id="v1",
            role=ReferenceRole.IDENTITY, content_sha256="xyz", approved=False,
        )
