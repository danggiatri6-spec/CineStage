import pytest

from cinestage.execution.character_references import (
    CharacterVisualAsset,
    build_character_references,
)


def asset(asset_id="portrait-a", actor_id="alice", version_id="v1"):
    return CharacterVisualAsset(
        asset_id=asset_id,
        actor_id=actor_id,
        content_sha256="a" * 64,
        uri=f"project://assets/{asset_id}.png",
        version_id=version_id,
    )


def test_builds_pinned_character_reference_from_catalogue_record():
    refs = build_character_references(["alice"], [asset()])
    assert len(refs) == 1
    assert refs[0].asset_id == "portrait-a"
    assert refs[0].actor_id == "alice"
    assert refs[0].role == "character"
    assert refs[0].content_sha256 == "a" * 64
    assert refs[0].version_id == "v1"
    assert refs[0].uri == "project://assets/portrait-a.png"


def test_requires_explicit_selection_when_actor_has_multiple_visual_versions():
    with pytest.raises(ValueError, match="select one explicitly"):
        build_character_references(["alice"], [asset(), asset("portrait-a-v2", version_id="v2")])
    refs = build_character_references(
        ["alice"],
        [asset(), asset("portrait-a-v2", version_id="v2")],
        selected_asset_by_actor={"alice": "portrait-a-v2"},
    )
    assert refs[0].asset_id == "portrait-a-v2"


def test_rejects_missing_or_cross_actor_reference_instead_of_guessing():
    with pytest.raises(ValueError, match="no character visual asset"):
        build_character_references(["alice"], [asset(actor_id="bob")])
    with pytest.raises(ValueError, match="not bound to actor"):
        build_character_references(
            ["alice", "bob"],
            [asset(), asset("portrait-b", "bob")],
            selected_asset_by_actor={"alice": "portrait-b"},
        )


def test_rejects_bad_hash_and_duplicate_asset_ids():
    bad = CharacterVisualAsset("bad", "alice", "not-a-hash", "project://bad", "v1")
    with pytest.raises(ValueError, match="invalid SHA-256"):
        build_character_references(["alice"], [bad])
    with pytest.raises(ValueError, match="duplicate character asset ID"):
        build_character_references(["alice"], [asset(), asset()])


def test_rejects_unknown_actor_selection():
    with pytest.raises(ValueError, match="unknown actor IDs"):
        build_character_references(["alice"], [asset()], selected_asset_by_actor={"bob": "portrait-a"})
