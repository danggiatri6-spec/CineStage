import json
from cinestage.assets.bible import AssetBible, AssetKind, AssetRecord, AssetVersion
from cinestage.celstudio.asset_sync import CelStudioAssetMapping, audit_celstudio_asset_mappings

def _bible(kind=AssetKind.CHARACTER):
    return AssetBible(project_id="project-1", bible_id="bible-1", assets=(AssetRecord(
        asset_id="asset-1", entity_id="entity-1", kind=kind, canonical_name="Mina",
        versions=(AssetVersion(version_id="v1", version_number=1, approved=True, locked=True),),
        active_version_id="v1"),))

def _project(tmp_path):
    (tmp_path / "characters").mkdir()
    (tmp_path / "sets").mkdir()
    (tmp_path / "script.json").write_text("{}", encoding="utf-8")
    (tmp_path / "characters" / "mina.json").write_text(json.dumps({
        "parts": {"head": {}, "body": {}},
        "rig": {"head": {}, "body": {}, "arms": {}, "legs": {}},
    }), encoding="utf-8")
    (tmp_path / "sets" / "room.json").write_text(json.dumps({"layers": []}), encoding="utf-8")
    return {"characters": {"mina": "characters/mina.json"},
            "sets": {"room": "sets/room.json"}, "props": {"cup": {"parts": []}}}

def test_character_mapping_requires_native_puppet_rig(tmp_path):
    audit = audit_celstudio_asset_mappings(_bible(), tmp_path, _project(tmp_path),
        [CelStudioAssetMapping("asset-1", "mina")])
    assert audit.valid and len(audit.compatible) == 1

def test_reference_image_only_character_is_not_native_rig(tmp_path):
    script = _project(tmp_path)
    (tmp_path / "characters" / "mina.json").write_text(
        json.dumps({"reference_image": "mina.png"}), encoding="utf-8")
    audit = audit_celstudio_asset_mappings(_bible(), tmp_path, script,
        [CelStudioAssetMapping("asset-1", "mina")])
    assert not audit.valid and "native character JSON" in audit.findings[0].message

def test_environment_and_prop_mappings_use_native_libraries(tmp_path):
    script = _project(tmp_path)
    env = audit_celstudio_asset_mappings(_bible(AssetKind.ENVIRONMENT), tmp_path, script,
        [CelStudioAssetMapping("asset-1", "room")])
    prop = audit_celstudio_asset_mappings(_bible(AssetKind.PROP), tmp_path, script,
        [CelStudioAssetMapping("asset-1", "cup")])
    assert env.valid and prop.valid

def test_mapping_rejects_project_path_escape(tmp_path):
    script = _project(tmp_path)
    (tmp_path.parent / "outside.json").write_text("{}", encoding="utf-8")
    script["characters"]["mina"] = "../outside.json"
    audit = audit_celstudio_asset_mappings(_bible(), tmp_path, script,
        [CelStudioAssetMapping("asset-1", "mina")])
    assert not audit.valid and "outside" in audit.findings[0].message

def test_wardrobe_remains_reference_only(tmp_path):
    audit = audit_celstudio_asset_mappings(_bible(AssetKind.WARDROBE), tmp_path, _project(tmp_path),
        [CelStudioAssetMapping("asset-1", "wardrobe-1")])
    assert not audit.valid and "reference-only" in audit.findings[0].message

def test_native_project_diagnostics_are_blocking(tmp_path):
    class NativeAdapter:
        def validate(self, root, script):
            return ["invalid native project"]
    audit = audit_celstudio_asset_mappings(_bible(), tmp_path, _project(tmp_path),
        [CelStudioAssetMapping("asset-1", "mina")], native_adapter=NativeAdapter())
    assert not audit.valid
    assert audit.findings[-1].code == "celstudio.native_project_validation_failed"
