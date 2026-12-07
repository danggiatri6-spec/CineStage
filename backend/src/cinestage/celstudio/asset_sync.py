"""Read-only Asset Bible to native CelStudio compatibility audit."""
from __future__ import annotations
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Iterable
from cinestage.assets.bible import AssetBible, AssetKind

@dataclass(frozen=True, slots=True)
class CelStudioAssetMapping:
    asset_id: str
    target_id: str

@dataclass(frozen=True, slots=True)
class CelStudioAssetFinding:
    code: str
    severity: str
    asset_id: str | None
    target_id: str | None
    message: str

@dataclass(frozen=True, slots=True)
class CelStudioAssetAudit:
    compatible: tuple[CelStudioAssetMapping, ...]
    findings: tuple[CelStudioAssetFinding, ...]
    @property
    def valid(self) -> bool:
        return not any(item.severity == "error" for item in self.findings)

def _safe_project_file(root: Path, relative: Any) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("CelStudio asset file reference must be a non-empty relative path")
    candidate = (root / relative).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("CelStudio asset file resolves outside the project directory")
    if not candidate.is_file():
        raise FileNotFoundError(f"CelStudio asset file does not exist: {relative}")
    return candidate

def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"CelStudio asset file is not valid UTF-8 JSON: {path.name}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"CelStudio asset file must contain a JSON object: {path.name}")
    return value

def audit_celstudio_asset_mappings(
    bible: AssetBible, project_root: str | Path, script: dict[str, Any],
    mappings: Iterable[CelStudioAssetMapping], *, native_adapter: Any | None = None,
) -> CelStudioAssetAudit:
    """Audit explicit native mappings without writing or translating asset files."""
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir() or not (root / "script.json").is_file():
        raise FileNotFoundError(f"Not a CelStudio project directory: {root}")
    if not isinstance(script, dict):
        raise TypeError("CelStudio script must be an object")
    characters, sets, props = (script.get("characters") or {}, script.get("sets") or {}, script.get("props") or {})
    if not all(isinstance(value, dict) for value in (characters, sets, props)):
        raise ValueError("CelStudio characters, sets and props libraries must be objects")
    assets = {asset.asset_id: asset for asset in bible.assets}
    findings, compatible = [], []
    seen_assets, seen_targets = set(), set()
    for mapping in mappings:
        if not isinstance(mapping, CelStudioAssetMapping):
            raise TypeError("mappings must contain CelStudioAssetMapping values")
        if mapping.asset_id in seen_assets:
            findings.append(CelStudioAssetFinding("celstudio.mapping_duplicate_asset", "error",
                mapping.asset_id, mapping.target_id, "An Asset Bible asset may be mapped only once."))
            continue
        seen_assets.add(mapping.asset_id)
        asset = assets.get(mapping.asset_id)
        if asset is None:
            findings.append(CelStudioAssetFinding("celstudio.asset_unknown", "error",
                mapping.asset_id, mapping.target_id, "Asset Bible asset does not exist."))
            continue
        if not isinstance(mapping.target_id, str) or not mapping.target_id.strip():
            findings.append(CelStudioAssetFinding("celstudio.target_id_empty", "error",
                asset.asset_id, mapping.target_id, "CelStudio target ID must not be blank."))
            continue
        version = asset.active_version
        if version is None or not version.approved:
            findings.append(CelStudioAssetFinding("celstudio.asset_version_not_approved", "error",
                asset.asset_id, mapping.target_id, "Only an approved active version can be mapped."))
            continue
        target_key = (asset.kind.value, mapping.target_id)
        if target_key in seen_targets:
            findings.append(CelStudioAssetFinding("celstudio.target_mapped_twice", "error",
                asset.asset_id, mapping.target_id, "CelStudio target is mapped more than once."))
            continue
        seen_targets.add(target_key)
        try:
            if asset.kind == AssetKind.CHARACTER:
                native = _read_json_object(_safe_project_file(root, characters.get(mapping.target_id)))
                if not isinstance(native.get("parts"), (dict, list)) or not native.get("parts"):
                    raise ValueError("native character JSON is missing its non-empty parts structure")
                if not isinstance(native.get("rig"), dict) or not native.get("rig"):
                    raise ValueError("native character JSON is missing its non-empty Puppet rig structure")
            elif asset.kind == AssetKind.ENVIRONMENT:
                _read_json_object(_safe_project_file(root, sets.get(mapping.target_id)))
            elif asset.kind == AssetKind.PROP:
                native = props.get(mapping.target_id)
                if not isinstance(native, dict) or not native:
                    raise ValueError("native prop ID is absent from CelStudio inline props library")
            else:
                raise ValueError(f"{asset.kind.value} assets remain reference-only; no native mapping exists")
        except (ValueError, OSError, TypeError) as exc:
            findings.append(CelStudioAssetFinding("celstudio.native_asset_incompatible", "error",
                asset.asset_id, mapping.target_id, str(exc)))
            continue
        compatible.append(mapping)
    if native_adapter is not None:
        diagnostics = native_adapter.validate(root, script)
        if diagnostics:
            findings.append(CelStudioAssetFinding("celstudio.native_project_validation_failed",
                "error", None, None,
                f"Native CelStudio compiler reported {len(diagnostics)} project diagnostic(s)."))
    return CelStudioAssetAudit(tuple(compatible), tuple(findings))
