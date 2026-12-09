import pytest

from cinestage.assets.bible import (
    AssetBible, AssetKind, AssetLock, AssetRecord, AssetReferenceImage,
    AssetVersion, ReferenceRole,
)
from cinestage.execution.character_references import build_character_references_from_bible


def _bible(*, approved=True, locked=True, extra_reference=False, kind=AssetKind.CHARACTER):
    refs = [
        AssetReferenceImage(
            reference_id="a" * 64,
            asset_version_id="hero-v1",
            role=ReferenceRole.IDENTITY,
            content_sha256="a" * 64,
            approved=True,
        )
    ]
    if extra_reference:
        refs.append(AssetReferenceImage(
            reference_id="b" * 64,
            asset_version_id="hero-v1",
            role=ReferenceRole.FRONT,
            content_sha256="b" * 64,
            approved=True,
        ))
    asset = AssetRecord(
        asset_id="hero-asset",
        entity_id="hero-entity",
        kind=kind,
        canonical_name="Hero",
        locks=AssetLock(identity=True, continuity=True),
        versions=(AssetVersion(
            version_id="hero-v1",
            version_number=1,
            approved=approved,
            locked=locked,
            reference_images=tuple(refs),
        ),),
        active_version_id="hero-v1",
    )
    return AssetBible(project_id="p1", bible_id="b1", assets=(asset,))


def _resolve(bible, **kwargs):
    return build_character_references_from_bible(
        ["actor-hero"],
        bible,
        actor_id_by_entity={"hero-entity": "actor-hero"},
        media_uri_by_reference_id={
            "a" * 64: "https://media.example.test/provider-media/token-a",
            "b" * 64: "https://media.example.test/provider-media/token-b",
        },
        **kwargs,
    )


def test_resolves_only_approved_active_locked_asset_bible_reference():
    refs = _resolve(_bible())
    assert len(refs) == 1
    assert refs[0].asset_id == "hero-asset"
    assert refs[0].version_id == "hero-v1"
    assert refs[0].actor_id == "actor-hero"
    assert refs[0].content_sha256 == "a" * 64
    assert refs[0].uri.startswith("https://")


def test_multiple_approved_references_require_explicit_selection():
    with pytest.raises(ValueError, match="select one explicitly"):
        _resolve(_bible(extra_reference=True))
    refs = _resolve(
        _bible(extra_reference=True),
        selected_reference_by_actor={"actor-hero": "b" * 64},
    )
    assert refs[0].content_sha256 == "b" * 64


@pytest.mark.parametrize(
    ("bible", "message"),
    [
        (_bible(approved=False), "no approved active version"),
        (_bible(locked=False), "not continuity-locked"),
        (_bible(kind=AssetKind.PROP), "not bound to a character"),
    ],
)
def test_rejects_unapproved_unlocked_or_non_character_assets(bible, message):
    with pytest.raises(ValueError, match=message):
        _resolve(bible)


def test_requires_explicit_actor_entity_mapping_and_media_uri():
    with pytest.raises(ValueError, match="no explicit Asset Bible entity mapping"):
        build_character_references_from_bible(
            ["actor-hero"], _bible(),
            actor_id_by_entity={},
            media_uri_by_reference_id={"a" * 64: "https://media.example.test/a"},
        )
    with pytest.raises(ValueError, match="no resolved provider media URL"):
        build_character_references_from_bible(
            ["actor-hero"], _bible(),
            actor_id_by_entity={"hero-entity": "actor-hero"},
            media_uri_by_reference_id={},
        )


def test_rejects_non_https_provider_media_urls():
    with pytest.raises(ValueError, match="must be HTTPS"):
        build_character_references_from_bible(
            ["actor-hero"], _bible(),
            actor_id_by_entity={"hero-entity": "actor-hero"},
            media_uri_by_reference_id={"a" * 64: "file:///tmp/hero.png"},
        )


def test_rejects_unapproved_reference_selection():
    with pytest.raises(ValueError, match="not approved"):
        _resolve(_bible(), selected_reference_by_actor={"actor-hero": "c" * 64})
