"""Asset media application service with explicit reference review."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
from uuid import uuid4
from .bible import AssetBible, AssetReferenceImage, AssetVersion, ReferenceRole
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
        self, bible: AssetBible, *, asset_id: str, version_id: str,
        data: bytes, mime_type: str, role: ReferenceRole,
        view: str | None = None, notes: str = "",
        publication_check: Callable[[str], None] | None = None,
    ) -> AssetReferenceUpload:
        asset = next((item for item in bible.assets if item.asset_id == asset_id), None)
        if asset is None:
            raise KeyError(f"asset not found: {asset_id}")
        version = next((item for item in asset.versions if item.version_id == version_id), None)
        if version is None:
            raise KeyError(f"asset version not found: {version_id}")
        if version.locked:
            raise ValueError("cannot add reference images to a locked asset version; create a new version")
        if publication_check is None:
            stored = self.store.put_image(data, mime_type=mime_type)
        else:
            stored = self.store.put_image(
                data, mime_type=mime_type, publication_check=publication_check,
            )
        existing = next((item for item in version.reference_images
                         if item.reference_id == stored.reference_id), None)
        if existing is not None:
            # The media digest is the stable reference ID. A retry may reuse it
            # only when its semantic classification is identical; silently
            # returning an existing reference with a different role/view would
            # make the caller believe metadata was updated when it was not.
            if existing.role != role or existing.view != view:
                raise ValueError(
                    "identical reference image already exists with a different role or view; "
                    "use a distinct image or explicitly edit the existing reference"
                )
            return AssetReferenceUpload(bible=bible, media=stored, reference=existing)
        reference = AssetReferenceImage(
            reference_id=stored.reference_id, asset_version_id=version_id,
            role=role, view=view, content_sha256=stored.content_sha256,
            approved=False, notes=notes,
        )
        updated_version = version.model_copy(
            update={"reference_images": (*version.reference_images, reference)}
        )
        updated_asset = asset.model_copy(update={
            "versions": tuple(updated_version if item.version_id == version_id else item
                              for item in asset.versions)
        })
        updated_bible = bible.model_copy(update={
            "assets": tuple(updated_asset if item.asset_id == asset_id else item
                            for item in bible.assets),
            "revision": bible.revision + 1,
        })
        return AssetReferenceUpload(bible=updated_bible, media=stored, reference=reference)


    @staticmethod
    def create_version(
        bible: AssetBible, *, asset_id: str, description: str | None = None,
    ) -> tuple[AssetBible, AssetVersion]:
        asset = next((item for item in bible.assets if item.asset_id == asset_id), None)
        if asset is None:
            raise KeyError(f"asset not found: {asset_id}")
        source = asset.active_version
        if source is None:
            raise ValueError("asset has no active version to branch from")
        version_id = f"ver-{uuid4().hex}"
        version = AssetVersion(
            version_id=version_id,
            version_number=max((item.version_number for item in asset.versions), default=0) + 1,
            description=source.description if description is None else description,
            appearance=dict(source.appearance),
            reference_images=tuple(
                reference.model_copy(update={
                    "asset_version_id": version_id,
                    "approved": False,
                })
                for reference in source.reference_images
            ),
            source_version_id=source.version_id,
            approved=False,
            locked=False,
        )
        updated_asset = asset.model_copy(update={
            "versions": (*asset.versions, version),
            "active_version_id": version_id,
        })
        updated_bible = bible.model_copy(update={
            "assets": tuple(updated_asset if item.asset_id == asset_id else item for item in bible.assets),
            "revision": bible.revision + 1,
        })
        return updated_bible, version

    @staticmethod
    def update_version_status(
        bible: AssetBible, *, asset_id: str, version_id: str,
        approved: bool | None = None, locked: bool | None = None,
    ) -> AssetBible:
        asset = next((item for item in bible.assets if item.asset_id == asset_id), None)
        if asset is None:
            raise KeyError(f"asset not found: {asset_id}")
        version = next((item for item in asset.versions if item.version_id == version_id), None)
        if version is None:
            raise KeyError(f"asset version not found: {version_id}")
        changes = {}
        if approved is not None:
            if locked is True and not (approved or version.approved):
                raise ValueError("an asset version must be approved before it can be locked")
            changes["approved"] = approved
            if approved is False:
                changes["locked"] = False
        if locked is not None:
            if locked and not (approved if approved is not None else version.approved):
                raise ValueError("an asset version must be approved before it can be locked")
            changes["locked"] = locked
        if not changes or all(getattr(version, key) == value for key, value in changes.items()):
            return bible
        updated_version = version.model_copy(update=changes)
        updated_asset = asset.model_copy(update={
            "versions": tuple(updated_version if item.version_id == version_id else item for item in asset.versions)
        })
        return bible.model_copy(update={
            "assets": tuple(updated_asset if item.asset_id == asset_id else item for item in bible.assets),
            "revision": bible.revision + 1,
        })

    @staticmethod
    def review_reference(
        bible: AssetBible, *, asset_id: str, version_id: str,
        reference_id: str, approved: bool,
    ) -> AssetBible:
        asset = next((item for item in bible.assets if item.asset_id == asset_id), None)
        if asset is None:
            raise KeyError(f"asset not found: {asset_id}")
        version = next((item for item in asset.versions if item.version_id == version_id), None)
        if version is None:
            raise KeyError(f"asset version not found: {version_id}")
        reference = next((item for item in version.reference_images
                          if item.reference_id == reference_id), None)
        if reference is None:
            raise KeyError(f"reference image not found: {reference_id}")
        if reference.approved == approved:
            return bible
        updated_reference = reference.model_copy(update={"approved": approved})
        updated_version = version.model_copy(update={
            "reference_images": tuple(
                updated_reference if item.reference_id == reference_id else item
                for item in version.reference_images
            )
        })
        updated_asset = asset.model_copy(update={
            "versions": tuple(updated_version if item.version_id == version_id else item
                              for item in asset.versions)
        })
        return bible.model_copy(update={
            "assets": tuple(updated_asset if item.asset_id == asset_id else item
                            for item in bible.assets),
            "revision": bible.revision + 1,
        })
