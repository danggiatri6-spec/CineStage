"""Asset media application service.

Uploads become version-scoped Asset Bible references. They are deliberately
unapproved until a human review step marks them approved; merely uploading an
image must never make it eligible for generation.
"""
from __future__ import annotations

from dataclasses import dataclass

from .bible import AssetBible, AssetReferenceImage, ReferenceRole
from .media import AssetMediaStore, StoredMedia


@dataclass(frozen=True)
class AssetReferenceUpload:
    bible: AssetBible
    media: StoredMedia
    reference: AssetReferenceImage


class AssetMediaService:
    def __init__(self, store: AssetMediaStore):
        self.store = store

    def add_reference_image(
        self,
        bible: AssetBible,
        *,
        asset_id: str,
        version_id: str,
        data: bytes,
        mime_type: str,
        role: ReferenceRole,
        view: str | None = None,
        notes: str = "",
    ) -> AssetReferenceUpload:
        """Persist bytes and append an unapproved reference to one exact version."""
        asset = next((item for item in bible.assets if item.asset_id == asset_id), None)
        if asset is None:
            raise KeyError(f"asset not found: {asset_id}")
        version = next((item for item in asset.versions if item.version_id == version_id), None)
        if version is None:
            raise KeyError(f"asset version not found: {version_id}")
        stored = self.store.put_image(data, mime_type=mime_type)

        existing = next(
            (item for item in version.reference_images if item.reference_id == stored.reference_id),
            None,
        )
        if existing is not None:
            # Idempotent retry: do not create a new Bible revision or duplicate ref.
            return AssetReferenceUpload(bible=bible, media=stored, reference=existing)

        reference = AssetReferenceImage(
            reference_id=stored.reference_id,
            asset_version_id=version_id,
            role=role,
            view=view,
            content_sha256=stored.content_sha256,
            approved=False,
            notes=notes,
        )
        updated_version = version.model_copy(
            update={"reference_images": (*version.reference_images, reference)}
        )
        updated_asset = asset.model_copy(
            update={
                "versions": tuple(
                    updated_version if item.version_id == version_id else item
                    for item in asset.versions
                )
            }
        )
        updated_bible = bible.model_copy(
            update={
                "assets": tuple(
                    updated_asset if item.asset_id == asset_id else item
                    for item in bible.assets
                ),
                "revision": bible.revision + 1,
            }
        )
        return AssetReferenceUpload(
            bible=updated_bible, media=stored, reference=reference
        )
