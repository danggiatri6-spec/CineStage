import json

import pytest

from cinestage.assets.bible import AssetBible, AssetKind, AssetRecord, AssetVersion
from cinestage.celstudio.asset_sync import CelStudioAssetMapping
from cinestage.celstudio.asset_manifest import (
    CelStudioAssetManifest,
    build_celstudio_asset_manifest,
    verify_celstudio_asset_manifest,
)


def _bible(version="v1", revision=1, kind=AssetKind.CHARACTER, approved=True, locked=True):
    return AssetBible(
        project_id="project-1", bible_id="bible-1", revision=revision,
        assets=(AssetRecord(
            asset_id="asset-1", entity_id="entity-1", kind=kind, canonical_name="Mina",
            versions=(
                AssetVersion(version_id="v1", version_number=1, approved=approved, locked=locked),
                *(() if version == "v1" else (
                    AssetVersion(version_id=version, version_number=2, approved=approved, locked=locked),
                )),
            ),
            active_version_id=version,
        ),),
    )


def _project(tmp_path, kind=AssetKind.CHARACTER):
    (tmp_path / "script.json").write_text("{}", encoding="utf-8")
    script = {"characters": {}, "sets": {}, "props": {}}
    if kind == AssetKind.CHARACTER:
        (tmp_path / "characters").mkdir()
        (tmp_path / "characters" / "mina.json").write_text(json.dumps({
            "parts": {"head": {}, "body": {}},
            "rig": {"head": {}, "body": {}, "arms": {}, "legs": {}},
        }), encoding="utf-8")
        script["characters"]["mina"] = "characters/mina.json"
        target = "mina"
    elif kind == AssetKind.ENVIRONMENT:
        (tmp_path / "sets").mkdir()
        (tmp_path / "sets" / "room.json").write_text('{"layers":[]}', encoding="utf-8")
        script["sets"]["room"] = "sets/room.json"
        target = "room"
    else:
        script["props"]["cup"] = {"parts": [{"name": "handle"}]}
        target = "cup"
    return script, target


def test_manifest_round_trip_and_native_asset_verification(tmp_path):
    script, target = _project(tmp_path)
    bible = _bible()
    manifest = build_celstudio_asset_manifest(
        bible, tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    restored = CelStudioAssetManifest.from_dict(manifest.to_dict())
    assert restored == manifest
    assert verify_celstudio_asset_manifest(restored, bible, tmp_path, script) == ()


def test_manifest_detects_asset_bible_version_drift(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    findings = verify_celstudio_asset_manifest(manifest, _bible("v2", revision=2), tmp_path, script)
    assert [item.code for item in findings] == ["celstudio.manifest_bible_revision_drift"]


def test_manifest_detects_native_character_file_drift(tmp_path):
    script, target = _project(tmp_path)
    bible = _bible()
    manifest = build_celstudio_asset_manifest(
        bible, tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    (tmp_path / "characters" / "mina.json").write_text(
        json.dumps({"parts": {"head": {}}, "rig": {"arms": {}}}), encoding="utf-8"
    )
    findings = verify_celstudio_asset_manifest(manifest, bible, tmp_path, script)
    assert [item.code for item in findings] == ["celstudio.manifest_native_drift"]


def test_manifest_detects_inline_prop_definition_drift(tmp_path):
    script, target = _project(tmp_path, AssetKind.PROP)
    bible = _bible(kind=AssetKind.PROP)
    manifest = build_celstudio_asset_manifest(
        bible, tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    script["props"]["cup"]["parts"].append({"name": "base"})
    findings = verify_celstudio_asset_manifest(manifest, bible, tmp_path, script)
    assert [item.code for item in findings] == ["celstudio.manifest_native_drift"]


def test_manifest_rejects_incompatible_mapping_before_pinning(tmp_path):
    script, target = _project(tmp_path)
    with pytest.raises(ValueError, match="cannot pin incompatible"):
        build_celstudio_asset_manifest(
            _bible(), tmp_path, script, [
                CelStudioAssetMapping("asset-1", target),
                CelStudioAssetMapping("asset-1", target),
            ]
        )


def test_manifest_identity_mismatch_is_blocking(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    other = AssetBible(project_id="another-project", bible_id="bible-1")
    findings = verify_celstudio_asset_manifest(manifest, other, tmp_path, script)
    assert findings[0].code == "celstudio.manifest_identity_mismatch"


def test_manifest_detects_revoked_asset_version_approval(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    findings = verify_celstudio_asset_manifest(
        manifest, _bible(approved=False), tmp_path, script
    )
    assert [item.code for item in findings] == ["celstudio.manifest_approval_revoked"]


def test_director_targets_must_be_pinned_by_manifest(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    findings = validate_director_targets_against_manifest(
        manifest, set_name="unmapped-room",
        character_by_actor={"mina": "unmapped-rig"},
    )
    assert {item.code for item in findings} == {
        "celstudio.manifest_unpinned_environment",
        "celstudio.manifest_unpinned_character",
    }


def test_director_targets_accept_explicitly_pinned_character(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    findings = validate_director_targets_against_manifest(
        manifest, set_name="room", character_by_actor={"mina": "mina"}
    )
    assert findings == ()


def test_manifest_requires_locked_version_when_asset_continuity_is_locked(tmp_path):
    script, target = _project(tmp_path)
    with pytest.raises(ValueError, match="continuity is locked"):
        build_celstudio_asset_manifest(
            _bible(locked=False), tmp_path, script,
            [CelStudioAssetMapping("asset-1", target)],
        )


def test_manifest_detects_revoked_continuity_version_lock(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    findings = verify_celstudio_asset_manifest(
        manifest, _bible(locked=False), tmp_path, script
    )
    assert [item.code for item in findings] == ["celstudio.manifest_lock_revoked"]


def test_manifest_detects_unrelated_asset_bible_revision_change(tmp_path):
    script, target = _project(tmp_path)
    manifest = build_celstudio_asset_manifest(
        _bible(), tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    changed = _bible(revision=2)
    findings = verify_celstudio_asset_manifest(manifest, changed, tmp_path, script)
    assert [item.code for item in findings] == ["celstudio.manifest_bible_revision_drift"]


def test_manifest_detects_celstudio_asset_index_drift(tmp_path):
    script, target = _project(tmp_path)
    bible = _bible()
    manifest = build_celstudio_asset_manifest(
        bible, tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    changed_script = {**script, "characters": {**script["characters"], "extra": "characters/extra.json"}}
    findings = verify_celstudio_asset_manifest(manifest, bible, tmp_path, changed_script)
    assert [item.code for item in findings] == ["celstudio.manifest_script_drift"]


def test_manifest_ignores_unrelated_film_timing_changes(tmp_path):
    script, target = _project(tmp_path)
    bible = _bible()
    manifest = build_celstudio_asset_manifest(
        bible, tmp_path, script, [CelStudioAssetMapping("asset-1", target)]
    )
    changed_script = {**script, "fps": 30, "shots": [{"id": "new-shot"}]}
    assert verify_celstudio_asset_manifest(manifest, bible, tmp_path, changed_script) == ()
