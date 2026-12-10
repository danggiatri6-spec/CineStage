"""Short-lived HMAC-signed HTTPS media URLs for provider ingestion.

The resolver re-reads the authoritative Asset Bible on every resolution. The
public endpoint re-checks approval again when the provider fetches the URL.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from .bible import AssetBible
from .media import AssetMediaStore
from .repository import AssetBibleRepository
from cinestage.execution.media_resolver import ProviderMediaReference


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ValueError("stored reference image has an unsupported or invalid signature")


class SignedAssetMediaTokens:
    def __init__(self, secret: bytes):
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("provider media signing secret must contain at least 32 bytes")
        self._secret = secret

    def issue(self, claims: dict) -> str:
        payload = _b64(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode())
        signature = _b64(hmac.new(self._secret, payload.encode(), hashlib.sha256).digest())
        return payload + "." + signature

    def verify(self, token: str) -> dict:
        if not isinstance(token, str) or len(token) > 4096 or token.count(".") != 1:
            raise ValueError("invalid provider media token")
        payload, supplied = token.split(".", 1)
        expected = _b64(hmac.new(self._secret, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(supplied, expected):
            raise ValueError("invalid provider media token signature")
        claims = json.loads(_unb64(payload))
        if not isinstance(claims, dict) or not isinstance(claims.get("exp"), int):
            raise ValueError("invalid provider media token claims")
        if claims["exp"] <= int(time.time()):
            raise ValueError("provider media token has expired")
        return claims


class SignedAssetMediaResolver:
    """Creates expiring bearer URLs after checking exact approved snapshot assets."""

    def __init__(
        self, *, repository: AssetBibleRepository, media_store: AssetMediaStore,
        public_base_url: str, signing_secret: bytes, ttl_seconds: int = 300,
    ):
        parsed = urlparse(public_base_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("provider media public_base_url must be an HTTPS origin")
        if parsed.query or parsed.fragment:
            raise ValueError("provider media public_base_url cannot include query or fragment")
        if parsed.path not in ("", "/"):
            raise ValueError("provider media public_base_url must be an origin without a path")
        if not 30 <= ttl_seconds <= 900:
            raise ValueError("provider media URL TTL must be between 30 and 900 seconds")
        self.repository = repository
        self.media_store = media_store
        self.public_base_url = public_base_url.rstrip("/")
        self.tokens = SignedAssetMediaTokens(signing_secret)
        self.ttl_seconds = ttl_seconds

    def _approved_reference(self, *, tenant_id: str, project_id: str, bible_id: str,
                            revision: int, asset_id: str, version_id: str, reference_id: str):
        bible = self.repository.get(
            tenant_id=tenant_id, project_id=project_id, bible_id=bible_id)
        if bible.project_id != project_id or bible.revision != revision:
            raise ValueError("Asset Bible revision no longer matches the immutable AssetSnapshot")
        asset = next((item for item in bible.assets if item.asset_id == asset_id), None)
        if asset is None:
            raise ValueError("asset is not part of the requested Asset Bible")
        version = next((item for item in asset.versions if item.version_id == version_id), None)
        if version is None or asset.active_version_id != version_id:
            raise ValueError("asset version is not the active version in the requested Asset Bible")
        reference = next((item for item in version.reference_images
                          if item.reference_id == reference_id), None)
        if reference is None or not reference.approved:
            raise ValueError("reference image is missing or not approved")
        if reference.asset_version_id != version_id:
            raise ValueError("reference image version binding mismatch")
        if not reference.content_sha256 or reference.content_sha256 != reference_id:
            raise ValueError("reference image content hash binding is invalid")
        return reference

    def resolve(self, *, reference_id: str, tenant_id: str, project_id: str,
                asset_snapshot_id: str, asset_snapshot_version: str,
                asset_snapshot_sha256: str) -> ProviderMediaReference:
        if ":r" not in asset_snapshot_id:
            raise ValueError("AssetSnapshot ID is malformed")
        bible_id, revision_text = asset_snapshot_id.rsplit(":r", 1)
        if not bible_id or not revision_text.isdigit() or asset_snapshot_version != revision_text:
            raise ValueError("AssetSnapshot identity/version mismatch")
        revision = int(revision_text)
        bible = self.repository.get(
            tenant_id=tenant_id, project_id=project_id, bible_id=bible_id)
        if bible.revision != revision:
            raise ValueError("Asset Bible changed after the immutable AssetSnapshot was compiled")
        from cinestage.director.compiler_models import AssetSnapshot
        snapshot = AssetSnapshot.from_asset_bible(bible)
        canonical_snapshot = json.dumps(
            snapshot.model_dump(mode="json", exclude_none=True),
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        )
        actual_snapshot_hash = hashlib.sha256(canonical_snapshot.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(actual_snapshot_hash, asset_snapshot_sha256):
            raise ValueError("AssetSnapshot SHA-256 does not match the authoritative Asset Bible")
        snapshot_bindings = [
            binding for binding in snapshot.assets
            if reference_id in binding.reference_images
        ]
        if len(snapshot_bindings) != 1:
            raise ValueError("reference image is not uniquely included in the immutable AssetSnapshot")
        matches = []
        for asset in bible.assets:
            version = asset.active_version
            if version is None:
                continue
            if any(ref.reference_id == reference_id for ref in version.reference_images):
                matches.append((asset, version))
        if len(matches) != 1:
            raise ValueError("reference image is not uniquely bound to an active snapshot asset")
        asset, version = matches[0]
        binding = snapshot_bindings[0]
        if binding.asset_id != asset.asset_id or binding.version_id != version.version_id:
            raise ValueError("reference image asset/version does not match the immutable AssetSnapshot")
        reference = self._approved_reference(
            tenant_id=tenant_id, project_id=project_id, bible_id=bible_id,
            revision=revision, asset_id=asset.asset_id, version_id=version.version_id,
            reference_id=reference_id)
        data = self.media_store.read(reference_id)
        digest = hashlib.sha256(data).hexdigest()
        if digest != reference.content_sha256:
            raise ValueError("stored media content hash does not match approved Asset Bible reference")
        mime_type = _mime(data)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=self.ttl_seconds)
        claims = {
            "tenant_id": tenant_id, "project_id": project_id, "bible_id": bible_id,
            "revision": revision, "asset_id": asset.asset_id, "version_id": version.version_id,
            "reference_id": reference_id, "content_sha256": digest, "mime_type": mime_type,
            "exp": int(expires_at.timestamp()),
        }
        token = self.tokens.issue(claims)
        uri = f"{self.public_base_url}/api/v1/assets/provider-media/{token}"
        return ProviderMediaReference(
            reference_id=reference_id, uri=uri, mime_type=mime_type,
            content_sha256=digest, expires_at=expires_at,
        )

    def resolve_scene(self, *, reference_id: str, tenant_id: str, project_id: str,
                      scene_id: str, scene_version_id: str, scene_revision: int) -> ProviderMediaReference:
        """Issue a signed provider URL for an approved reference in an exact scene revision."""
        repository = getattr(self, "scene_repository", None)
        if repository is None:
            raise ValueError("scene registry is not configured on the provider media resolver")
        package, actual_revision = repository.get_record(
            tenant_id=tenant_id, project_id=project_id, scene_id=scene_id
        )
        if actual_revision != scene_revision:
            raise ValueError("scene registry revision changed after the shot was authorized")
        if package.scene.reference_status != "approved":
            raise ValueError("scene is not approved for generation")
        version = next((item for item in package.versions
                        if item.scene_version_id == scene_version_id), None)
        if version is None or version.approval != "approved":
            raise ValueError("scene version is missing or not approved")
        reference = next((item for item in package.reference_assets
                          if item.content_sha256 == reference_id
                          and item.scene_version_id == scene_version_id), None)
        if reference is None or reference.approval != "approved":
            raise ValueError("scene reference image is missing or not approved")
        if reference.scene_id != scene_id or reference.content_sha256 != reference_id:
            raise ValueError("scene reference identity or hash binding is invalid")
        data = self.media_store.read(reference_id)
        digest = hashlib.sha256(data).hexdigest()
        if digest != reference.content_sha256:
            raise ValueError("stored scene media hash does not match the approved reference")
        mime_type = _mime(data)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=self.ttl_seconds)
        claims = {
            "media_kind": "scene", "tenant_id": tenant_id, "project_id": project_id,
            "scene_id": scene_id, "scene_version_id": scene_version_id,
            "scene_revision": scene_revision, "reference_id": reference_id,
            "content_sha256": digest, "mime_type": mime_type,
            "exp": int(expires_at.timestamp()),
        }
        token = self.tokens.issue(claims)
        uri = f"{self.public_base_url}/api/v1/assets/provider-media/{token}"
        return ProviderMediaReference(
            reference_id=reference_id, uri=uri, mime_type=mime_type,
            content_sha256=digest, expires_at=expires_at,
        )

    def read_token(self, token: str) -> tuple[bytes, str]:
        claims = self.tokens.verify(token)
        if claims.get("media_kind") == "scene":
            required = {"media_kind", "tenant_id", "project_id", "scene_id",
                        "scene_version_id", "scene_revision", "reference_id",
                        "content_sha256", "mime_type", "exp"}
            if set(claims) != required:
                raise ValueError("scene provider media token has an invalid claim set")
            repository = getattr(self, "scene_repository", None)
            if repository is None:
                raise ValueError("scene registry is not configured")
            package, revision = repository.get_record(
                tenant_id=claims["tenant_id"], project_id=claims["project_id"],
                scene_id=claims["scene_id"])
            if revision != claims["scene_revision"] or package.scene.reference_status != "approved":
                raise ValueError("scene revision is no longer approved")
            version = next((item for item in package.versions
                            if item.scene_version_id == claims["scene_version_id"]), None)
            reference = next((item for item in package.reference_assets
                              if item.content_sha256 == claims["reference_id"]
                              and item.scene_version_id == claims["scene_version_id"]), None)
            if version is None or version.approval != "approved" or reference is None or reference.approval != "approved":
                raise ValueError("scene reference is no longer approved")
            data = self.media_store.read(claims["reference_id"])
            digest = hashlib.sha256(data).hexdigest()
            mime_type = _mime(data)
            if digest != claims["content_sha256"] or digest != reference.content_sha256 or mime_type != claims["mime_type"]:
                raise ValueError("scene provider media content changed after URL issuance")
            return data, mime_type
        required = {"tenant_id", "project_id", "bible_id", "revision", "asset_id",
                    "version_id", "reference_id", "content_sha256", "mime_type", "exp"}
        if set(claims) != required:
            raise ValueError("provider media token has an invalid claim set")
        reference = self._approved_reference(
            tenant_id=claims["tenant_id"], project_id=claims["project_id"],
            bible_id=claims["bible_id"], revision=claims["revision"],
            asset_id=claims["asset_id"], version_id=claims["version_id"],
            reference_id=claims["reference_id"])
        data = self.media_store.read(claims["reference_id"])
        digest = hashlib.sha256(data).hexdigest()
        mime_type = _mime(data)
        if (digest != claims["content_sha256"] or digest != reference.content_sha256
                or mime_type != claims["mime_type"]):
            raise ValueError("provider media content changed after URL issuance")
        return data, mime_type
