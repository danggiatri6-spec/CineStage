"""Immutable, read-only version pins between Asset Bible and CelStudio assets."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

from cinestage.assets.bible import AssetBible
from .asset_sync import (
    CelStudioAssetFinding,
    CelStudioAssetMapping,
    audit_celstudio_asset_mappings,
    _read_json_object,
    _safe_project_file,
)


@dataclass(frozen=True, slots=True)
class CelStudioAssetPin:
    asset_id: str
    asset_version_id: str
    asset_kind: str
    target_id: str
    native_path: str | None
    native_sha256: str


@dataclass(frozen=True, slots=True)
class CelStudioAssetManifest:
    schema_version: int
    project_id: str
    bible_id: str
    bible_revision: int
    celstudio_asset_index_sha256: str
    pins: tuple[CelStudioAssetPin, ...]

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("unsupported CelStudio asset manifest schema")
        if not self.project_id or not self.bible_id or self.bible_revision < 1:
            raise ValueError("manifest identity and revision are required")
        if len(self.celstudio_asset_index_sha256) != 64 or any(
            c not in "0123456789abcdef" for c in self.celstudio_asset_index_sha256
        ):
            raise ValueError("manifest celstudio_asset_index_sha256 must be a lowercase SHA-256 digest")
        asset_ids = [pin.asset_id for pin in self.pins]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("manifest asset pins must be unique")
        native_targets = [(pin.asset_kind, pin.target_id) for pin in self.pins]
        if len(native_targets) != len(set(native_targets)):
            raise ValueError("a CelStudio native target may be pinned only once per asset kind")
        for pin in self.pins:
            if not all(isinstance(value, str) and value.strip() for value in (
                pin.asset_id, pin.asset_version_id, pin.target_id, pin.asset_kind
            )):
                raise ValueError("asset pin identity, version, kind and target are required")
            if pin.asset_kind not in {"character", "environment", "prop"}:
                raise ValueError("asset pin kind is not supported by native CelStudio")
            if pin.asset_kind in {"character", "environment"} and (
                not isinstance(pin.native_path, str) or not pin.native_path.strip()
            ):
                raise ValueError("file-backed native asset pins require a relative path")
            if pin.asset_kind == "prop" and pin.native_path is not None:
                raise ValueError("inline prop pins must not contain a filesystem path")
            if len(pin.native_sha256) != 64 or any(c not in "0123456789abcdef" for c in pin.native_sha256):
                raise ValueError("asset pin native_sha256 must be a lowercase SHA-256 digest")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "bible_id": self.bible_id,
            "bible_revision": self.bible_revision,
            "celstudio_asset_index_sha256": self.celstudio_asset_index_sha256,
            "pins": [
                {
                    "asset_id": p.asset_id,
                    "asset_version_id": p.asset_version_id,
                    "asset_kind": p.asset_kind,
                    "target_id": p.target_id,
                    "native_path": p.native_path,
                    "native_sha256": p.native_sha256,
                }
                for p in self.pins
            ],
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "CelStudioAssetManifest":
        if not isinstance(value, dict) or not isinstance(value.get("pins"), list):
            raise ValueError("manifest must be an object containing a pins array")
        allowed = {"schema_version", "project_id", "bible_id", "bible_revision", "celstudio_asset_index_sha256", "pins"}
        if set(value) - allowed:
            raise ValueError("manifest contains unknown top-level fields")
        pins = []
        for item in value["pins"]:
            if not isinstance(item, dict):
                raise ValueError("manifest pin must be an object")
            pins.append(CelStudioAssetPin(**item))
        return cls(
            schema_version=value.get("schema_version"),
            project_id=value.get("project_id"),
            bible_id=value.get("bible_id"),
            bible_revision=value.get("bible_revision"),
            celstudio_asset_index_sha256=value.get("celstudio_asset_index_sha256"),
            pins=tuple(pins),
        )




def _asset_index_digest(script: dict[str, Any]) -> str:
    index = {
        "characters": script.get("characters") or {},
        "sets": script.get("sets") or {},
        "props": script.get("props") or {},
    }
    payload = json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _native_digest(root: Path, script: dict[str, Any], kind: str, target_id: str) -> tuple[str | None, str]:
    if kind == "character":
        relative = script["characters"][target_id]
        path = _safe_project_file(root, relative)
        return str(Path(relative).as_posix()), hashlib.sha256(path.read_bytes()).hexdigest()
    if kind == "environment":
        relative = script["sets"][target_id]
        path = _safe_project_file(root, relative)
        return str(Path(relative).as_posix()), hashlib.sha256(path.read_bytes()).hexdigest()
    if kind == "prop":
        payload = json.dumps(script["props"][target_id], ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        return None, hashlib.sha256(payload).hexdigest()
    raise ValueError(f"unsupported native CelStudio asset kind: {kind}")


def build_celstudio_asset_manifest(
    bible: AssetBible,
    project_root: str | Path,
    script: dict[str, Any],
    mappings: Iterable[CelStudioAssetMapping],
    *,
    native_adapter: Any | None = None,
) -> CelStudioAssetManifest:
    """Create a version pin only when every requested mapping passes native audit."""
    mapping_list = tuple(mappings)
    audit = audit_celstudio_asset_mappings(
        bible, project_root, script, mapping_list, native_adapter=native_adapter
    )
    if not audit.valid or len(audit.compatible) != len(mapping_list):
        details = "; ".join(f"{f.code}: {f.message}" for f in audit.findings)
        raise ValueError("cannot pin incompatible CelStudio assets" + (f": {details}" if details else ""))
    root = Path(project_root).expanduser().resolve()
    assets = {asset.asset_id: asset for asset in bible.assets}
    pins = []
    for mapping in audit.compatible:
        asset = assets[mapping.asset_id]
        version = asset.active_version
        if version is None:
            raise ValueError(f"asset {asset.asset_id} has no active version")
        if not version.approved:
            raise ValueError(f"asset {asset.asset_id} active version is not approved")
        if asset.locks.continuity and not version.locked:
            raise ValueError(f"asset {asset.asset_id} continuity is locked but its active version is not locked")
        native_path, digest = _native_digest(root, script, asset.kind.value, mapping.target_id)
        pins.append(CelStudioAssetPin(
            asset_id=asset.asset_id,
            asset_version_id=version.version_id,
            asset_kind=asset.kind.value,
            target_id=mapping.target_id,
            native_path=native_path,
            native_sha256=digest,
        ))
    return CelStudioAssetManifest(
        schema_version=1,
        project_id=bible.project_id,
        bible_id=bible.bible_id,
        bible_revision=bible.revision,
        celstudio_asset_index_sha256=_asset_index_digest(script),
        pins=tuple(pins),
    )


def verify_celstudio_asset_manifest(
    manifest: CelStudioAssetManifest,
    bible: AssetBible,
    project_root: str | Path,
    script: dict[str, Any],
) -> tuple[CelStudioAssetFinding, ...]:
    """Verify both sides of every pin; never repairs or mutates either project."""
    findings: list[CelStudioAssetFinding] = []
    if (manifest.project_id, manifest.bible_id) != (bible.project_id, bible.bible_id):
        return (CelStudioAssetFinding(
            "celstudio.manifest_identity_mismatch", "error", None, None,
            "Manifest project or Asset Bible identity does not match the supplied Asset Bible.",
        ),)
    if manifest.bible_revision != bible.revision:
        return (CelStudioAssetFinding(
            "celstudio.manifest_bible_revision_drift", "error", None, None,
            "Asset Bible revision differs from the revision captured by the manifest.",
        ),)
    current_script_hash = _asset_index_digest(script)
    if current_script_hash != manifest.celstudio_asset_index_sha256:
        return (CelStudioAssetFinding(
            "celstudio.manifest_script_drift", "error", None, None,
            "CelStudio native asset library index differs from the manifest snapshot.",
        ),)
    root = Path(project_root).expanduser().resolve()
    mappings = tuple(
        CelStudioAssetMapping(asset_id=pin.asset_id, target_id=pin.target_id)
        for pin in manifest.pins
    )
    audit = audit_celstudio_asset_mappings(bible, root, script, mappings)
    # Approval revocation is reported below with manifest-specific context.
    findings.extend(
        finding for finding in audit.findings
        if finding.code != "celstudio.asset_version_not_approved"
    )
    assets = {asset.asset_id: asset for asset in bible.assets}
    for pin in manifest.pins:
        asset = assets.get(pin.asset_id)
        if asset is None:
            findings.append(CelStudioAssetFinding(
                "celstudio.manifest_asset_missing", "error", pin.asset_id, pin.target_id,
                "Pinned Asset Bible asset no longer exists.",
            ))
            continue
        version = asset.active_version
        if version is None or version.version_id != pin.asset_version_id:
            findings.append(CelStudioAssetFinding(
                "celstudio.manifest_version_drift", "error", pin.asset_id, pin.target_id,
                "Asset Bible active version differs from the pinned version.",
            ))
            continue
        if not version.approved:
            findings.append(CelStudioAssetFinding(
                "celstudio.manifest_approval_revoked", "error", pin.asset_id, pin.target_id,
                "The pinned Asset Bible version is no longer approved.",
            ))
            continue
        if asset.locks.continuity and not version.locked:
            findings.append(CelStudioAssetFinding(
                "celstudio.manifest_lock_revoked", "error", pin.asset_id, pin.target_id,
                "Asset Bible continuity is locked but the active version is no longer locked.",
            ))
            continue
        if asset.kind.value != pin.asset_kind:
            findings.append(CelStudioAssetFinding(
                "celstudio.manifest_kind_mismatch", "error", pin.asset_id, pin.target_id,
                "Asset kind differs from the pinned native mapping.",
            ))
            continue
        try:
            native_path, digest = _native_digest(root, script, pin.asset_kind, pin.target_id)
            if native_path != pin.native_path or digest != pin.native_sha256:
                findings.append(CelStudioAssetFinding(
                    "celstudio.manifest_native_drift", "error", pin.asset_id, pin.target_id,
                    "CelStudio native asset path or content hash differs from the pinned manifest.",
                ))
        except (KeyError, ValueError, OSError, TypeError) as exc:
            findings.append(CelStudioAssetFinding(
                "celstudio.manifest_native_missing", "error", pin.asset_id, pin.target_id,
                f"Unable to resolve pinned CelStudio asset: {exc}",
            ))
    return tuple(findings)


def validate_director_targets_against_manifest(
    manifest: CelStudioAssetManifest,
    *,
    set_name: str,
    character_by_actor: dict[str, str],
) -> tuple[CelStudioAssetFinding, ...]:
    """Require every Director-selected native character and set to be explicitly pinned."""
    findings: list[CelStudioAssetFinding] = []
    pinned_characters = {
        pin.target_id for pin in manifest.pins if pin.asset_kind == "character"
    }
    pinned_sets = {
        pin.target_id for pin in manifest.pins if pin.asset_kind == "environment"
    }
    if set_name not in pinned_sets:
        findings.append(CelStudioAssetFinding(
            "celstudio.manifest_unpinned_environment", "error", None, set_name,
            "Director preview selected a CelStudio set that is not pinned by the Asset Bible manifest.",
        ))
    if not isinstance(character_by_actor, dict) or not character_by_actor:
        findings.append(CelStudioAssetFinding(
            "celstudio.manifest_character_mapping_empty", "error", None, None,
            "Director preview must map at least one actor to a pinned native character.",
        ))
    else:
        for actor_id, target_id in character_by_actor.items():
            if not isinstance(target_id, str) or target_id not in pinned_characters:
                findings.append(CelStudioAssetFinding(
                    "celstudio.manifest_unpinned_character", "error", None,
                    target_id if isinstance(target_id, str) else None,
                    f"Director actor '{actor_id}' maps to a CelStudio character not pinned by the Asset Bible manifest.",
                ))
    return tuple(findings)
