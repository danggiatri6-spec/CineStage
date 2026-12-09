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
        (_bible(approved=False), "not approved"),
        (_bible(locked=False), "not locked"),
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



def _continuity_bible(*, wardrobe_relationship=True, approved=True, locked=True, extra_reference=False):
    from cinestage.assets.bible import AssetRelationship, AssetRelationshipKind

    def record(asset_id, entity_id, kind, version_id, digest):
        refs = [AssetReferenceImage(
            reference_id=digest,
            asset_version_id=version_id,
            role=ReferenceRole.DETAIL,
            content_sha256=digest,
            approved=True,
        )]
        if extra_reference:
            other = ("c" if digest[0] == "d" else "d") * 64
            refs.append(AssetReferenceImage(
                reference_id=other, asset_version_id=version_id,
                role=ReferenceRole.FRONT, content_sha256=other, approved=True,
            ))
        return AssetRecord(
            asset_id=asset_id, entity_id=entity_id, kind=kind,
            canonical_name=entity_id.title(),
            locks=AssetLock(continuity=True),
            versions=(AssetVersion(
                version_id=version_id, version_number=1,
                approved=approved, locked=locked, reference_images=tuple(refs),
            ),),
            active_version_id=version_id,
        )

    assets = (
        record("scene-asset", "scene-entity", AssetKind.ENVIRONMENT, "scene-v1", "d" * 64),
        record("coat-asset", "coat-entity", AssetKind.WARDROBE, "coat-v1", "e" * 64),
        record("cup-asset", "cup-entity", AssetKind.PROP, "cup-v1", "f" * 64),
        record("hero-asset", "hero-entity", AssetKind.CHARACTER, "hero-v1", "a" * 64),
    )
    relationships = (
        AssetRelationship(
            relationship_id="wears-hero-coat",
            source_entity_id="hero-entity",
            target_entity_id="coat-entity",
            kind=AssetRelationshipKind.WEARS,
        ),
    ) if wardrobe_relationship else ()
    return AssetBible(project_id="p1", bible_id="b2", assets=assets, relationships=relationships)


def test_resolves_approved_scene_wardrobe_and_prop_assets_with_explicit_wearer():
    from cinestage.execution.character_references import build_scene_wardrobe_prop_references_from_bible

    bible = _continuity_bible()
    refs = build_scene_wardrobe_prop_references_from_bible(
        ["scene-entity", "coat-entity", "cup-entity"],
        bible,
        media_uri_by_reference_id={
            "d" * 64: "https://media.example.test/scene",
            "e" * 64: "https://media.example.test/coat",
            "f" * 64: "https://media.example.test/cup",
        },
        actor_entity_by_actor={"actor-hero": "hero-entity"},
        wardrobe_actor_by_entity={"coat-entity": "actor-hero"},
    )
    assert [item.role for item in refs] == ["scene", "wardrobe", "prop"]
    assert refs[1].actor_id == "actor-hero"
    assert refs[0].version_id == "scene-v1"


def test_wardrobe_requires_explicit_actor_and_bible_wears_relationship():
    from cinestage.execution.character_references import build_scene_wardrobe_prop_references_from_bible

    bible = _continuity_bible()
    args = dict(
        entity_ids=["coat-entity"], bible=bible,
        media_uri_by_reference_id={"e" * 64: "https://media.example.test/coat"},
    )
    with pytest.raises(ValueError, match="explicit actor assignment"):
        build_scene_wardrobe_prop_references_from_bible(**args)
    with pytest.raises(ValueError, match="no WEARS relationship"):
        without_relationship = dict(args)
        without_relationship["bible"] = _continuity_bible(wardrobe_relationship=False)
        build_scene_wardrobe_prop_references_from_bible(
            **{**without_relationship,
               "actor_entity_by_actor": {"actor-hero": "hero-entity"},
               "wardrobe_actor_by_entity": {"coat-entity": "actor-hero"}},
        )


def test_scene_wardrobe_prop_reference_selection_and_approval_fail_closed():
    from cinestage.execution.character_references import build_scene_wardrobe_prop_references_from_bible

    bible = _continuity_bible(extra_reference=True)
    with pytest.raises(ValueError, match="select one explicitly"):
        build_scene_wardrobe_prop_references_from_bible(
            ["scene-entity"], bible,
            media_uri_by_reference_id={
                "d" * 64: "https://media.example.test/scene",
                "c" * 64: "https://media.example.test/scene-alt",
            },
        )
    with pytest.raises(ValueError, match="not locked"):
        build_scene_wardrobe_prop_references_from_bible(
            ["scene-entity"], _continuity_bible(locked=False),
            media_uri_by_reference_id={"d" * 64: "https://media.example.test/scene"},
        )
