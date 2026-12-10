"""Authorization-gated creation and execution of compiled Director routes."""
from __future__ import annotations

from typing import Any
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from .store import JobStore
from .providers import GenerationProvider
from .models import ExecutionJob
from .leases import LeaseHeartbeat
from .principal import ExecutionPrincipal
from .media_resolver import ProviderMediaResolver
from urllib.parse import urlparse


class AuthorizationError(PermissionError):
    pass


class ExecutionRejectedError(ValueError):
    pass


class ExecutionService:
    def __init__(self, store: JobStore, providers: dict[str, GenerationProvider], *,
                 media_resolver: ProviderMediaResolver | None = None):
        self.store, self.providers = store, providers
        self.media_resolver = media_resolver
        self.asset_bible_repository = None
        self.scene_repository = None

    def _provider_for(self, provider_id: str, model_id: str):
        """Resolve a registered model exactly, retaining support for simple provider maps."""
        lookup = getattr(self.providers, "provider_for", None)
        if callable(lookup):
            return lookup(provider_id, model_id)
        provider = self.providers.get(provider_id)
        if provider is None or getattr(provider, "model_id", None) != model_id:
            return None
        return provider

    @staticmethod
    def _shot_manifests(package: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        raw = package.get("shot_control_manifests") or ()
        if not isinstance(raw, (list, tuple)):
            raise ExecutionRejectedError("shot_control_manifests must be a list")
        from .control_manifest import ShotControlManifest
        manifests = []
        seen_shots = set()
        for item in raw:
            try:
                manifest = ShotControlManifest.model_validate(item)
            except Exception as exc:
                raise ExecutionRejectedError(f"invalid shot control manifest: {exc}") from exc
            if manifest.shot_id in seen_shots:
                raise ExecutionRejectedError("shot control manifest IDs must be unique")
            seen_shots.add(manifest.shot_id)
            manifests.append(manifest.model_dump(mode="json"))
        return tuple(manifests)

    @classmethod
    def _reference_ids(cls, package: dict[str, Any]) -> tuple[str, ...]:
        ids = []
        for binding in package.get("asset_bindings") or ():
            for reference_id in binding.get("reference_images") or ():
                if not isinstance(reference_id, str) or not reference_id.strip():
                    raise ExecutionRejectedError("asset reference image IDs must be non-empty strings")
                ids.append(reference_id)
        legacy_ids = tuple(ids)
        if len(legacy_ids) != len(set(legacy_ids)):
            raise ExecutionRejectedError("duplicate asset reference image IDs are not allowed")
        # Asset Bible ReferenceAsset.content_sha256 is the content-addressed
        # reference ID. Repeated use across shots is valid and resolved once.
        for manifest in cls._shot_manifests(package):
            for reference in manifest.get("references", ()):
                reference_id = reference.get("content_sha256")
                if not isinstance(reference_id, str) or len(reference_id) != 64:
                    raise ExecutionRejectedError("shot references require a content-addressed SHA-256 reference ID")
                ids.append(reference_id)
        return tuple(dict.fromkeys(ids))

    def _require_media_resolver(self, package: dict[str, Any]) -> None:
        if self._reference_ids(package) and self.media_resolver is None:
            raise ExecutionRejectedError(
                "approved Asset Bible references require a configured provider media resolver"
            )
        if package.get("scene_bindings") and (
            self.media_resolver is None
            or not callable(getattr(self.media_resolver, "resolve_scene", None))
        ):
            raise ExecutionRejectedError(
                "scene generation requires a provider media resolver with signed scene-reference support"
            )


    def _verify_authoritative_asset_snapshot(self, package: dict[str, Any], principal: ExecutionPrincipal) -> None:
        """Reject client-forged snapshots before authorization or job creation."""
        from cinestage.director.compiler_models import AssetSnapshot

        snapshot_id = package.get("asset_snapshot_id")
        snapshot_version = package.get("asset_snapshot_version")
        snapshot_hash = package.get("asset_snapshot_sha256")
        if not isinstance(snapshot_id, str) or ":r" not in snapshot_id:
            raise ExecutionRejectedError("a server-verifiable AssetSnapshot identity is required")
        bible_id, revision_text = snapshot_id.rsplit(":r", 1)
        if not bible_id or not revision_text.isdigit() or str(snapshot_version) != revision_text:
            raise ExecutionRejectedError("AssetSnapshot identity/version mismatch")
        if not isinstance(snapshot_hash, str) or len(snapshot_hash) != 64:
            raise ExecutionRejectedError("AssetSnapshot SHA-256 is missing or invalid")
        repository = self.asset_bible_repository
        if repository is None:
            raise ExecutionRejectedError("authoritative Asset Bible repository is not configured")
        try:
            bible = repository.get(tenant_id=principal.tenant_id,
                                  project_id=principal.project_id, bible_id=bible_id)
            authoritative = AssetSnapshot.from_asset_bible(bible)
        except Exception as exc:
            raise ExecutionRejectedError(
                f"authoritative Asset Bible snapshot is unavailable: {exc}"
            ) from exc
        if authoritative.snapshot_id != snapshot_id or authoritative.version != revision_text:
            raise ExecutionRejectedError("AssetSnapshot no longer matches the authoritative Asset Bible revision")
        actual_hash = self._canonical_hash(authoritative.model_dump(mode="json", exclude_none=True))
        if not hmac.compare_digest(actual_hash, snapshot_hash):
            raise ExecutionRejectedError("AssetSnapshot hash does not match the authoritative Asset Bible")
        by_entity = {asset.entity_id: asset for asset in authoritative.assets}
        supplied = package.get("asset_bindings") or []
        seen = set()
        for binding in supplied:
            if not isinstance(binding, dict):
                raise ExecutionRejectedError("generation asset binding is malformed")
            entity_id = binding.get("entity_id")
            if not isinstance(entity_id, str) or entity_id in seen:
                raise ExecutionRejectedError("generation asset bindings must have unique entity IDs")
            seen.add(entity_id)
            expected = by_entity.get(entity_id)
            if expected is None:
                raise ExecutionRejectedError("generation asset binding is absent from the authoritative Asset Bible")
            expected_binding = {
                "entity_id": expected.entity_id, "asset_id": expected.asset_id,
                "version_id": expected.version_id, "asset_type": expected.asset_type,
                "content_hash": expected.content_hash,
                "reference_images": list(expected.reference_images),
            }
            if {key: binding.get(key) for key in expected_binding} != expected_binding:
                raise ExecutionRejectedError("generation asset binding differs from the authoritative Asset Bible")
        supplied_refs = {ref for binding in supplied for ref in (binding.get("reference_images") or [])}
        task_refs = set(package.get("task_parameters", {}).get("reference_images") or [])
        if supplied_refs != task_refs:
            raise ExecutionRejectedError("prompt reference list differs from its immutable asset bindings")
        # Shot-specific controls are independently pinned to the authoritative
        # Asset Bible snapshot; a client cannot inject a foreign asset/version/hash.
        by_asset_id = {asset.asset_id: asset for asset in authoritative.assets}
        expected_types = {
            "character": "character", "scene": "environment",
            "wardrobe": "wardrobe", "prop": "prop",
        }
        for manifest in self._shot_manifests(package):
            for reference in manifest.get("references", ()):
                asset = by_asset_id.get(reference.get("asset_id"))
                if asset is None:
                    raise ExecutionRejectedError("shot reference asset is absent from the authoritative Asset Bible")
                expected_type = expected_types.get(reference.get("role"))
                if expected_type is not None and asset.asset_type != expected_type:
                    raise ExecutionRejectedError("shot reference role does not match its authoritative Asset Bible asset")
                if reference.get("version_id") != asset.version_id:
                    raise ExecutionRejectedError("shot reference version differs from the authoritative Asset Bible")
                if reference.get("content_sha256") not in asset.reference_images:
                    raise ExecutionRejectedError("shot reference hash is not an approved reference in the authoritative Asset Bible")

    def _verify_scene_bindings(self, package: dict[str, Any], *, tenant_id: str, project_id: str) -> tuple[dict[str, Any], ...]:
        """Resolve and preflight every shot's scene against the authoritative project registry."""
        raw = package.get("scene_bindings") or ()
        if not isinstance(raw, (list, tuple)):
            raise ExecutionRejectedError("scene_bindings must be a list")
        if not raw:
            return ()
        repository = self.scene_repository
        if repository is None:
            raise ExecutionRejectedError("authoritative scene registry is not configured")
        from .scene_continuity import ShotSceneBinding, preflight_scene_binding
        raw_manifests = package.get("shot_control_manifests") or ()
        if not isinstance(raw_manifests, (list, tuple)):
            raise ExecutionRejectedError("shot_control_manifests must be a list")
        manifest_ids = set()
        for item in raw_manifests:
            if not isinstance(item, dict) or not isinstance(item.get("shot_id"), str) or not item["shot_id"].strip():
                raise ExecutionRejectedError("shot control manifest is missing a valid shot_id")
            manifest_ids.add(item["shot_id"])
        seen_shots: set[str] = set()
        snapshots: list[dict[str, Any]] = []
        for raw_binding in raw:
            try:
                binding = ShotSceneBinding.model_validate(raw_binding)
            except Exception as exc:
                raise ExecutionRejectedError(f"invalid shot scene binding: {exc}") from exc
            if binding.shot_id in seen_shots:
                raise ExecutionRejectedError("scene binding shot IDs must be unique")
            seen_shots.add(binding.shot_id)
            if manifest_ids and binding.shot_id not in manifest_ids:
                raise ExecutionRejectedError("scene binding does not match a shot control manifest")
            try:
                scene_package, revision = repository.get_record(
                    tenant_id=tenant_id, project_id=project_id, scene_id=binding.scene_id
                )
            except Exception as exc:
                raise ExecutionRejectedError(
                    f"authoritative scene {binding.scene_id!r} is unavailable: {exc}"
                ) from exc
            result = preflight_scene_binding(scene_package, binding)
            if not result.ready:
                raise ExecutionRejectedError(
                    f"scene continuity preflight failed for shot {binding.shot_id}: "
                    + "; ".join(result.blockers)
                )
            snapshots.append({
                "scene_revision": revision,
                "binding": binding.model_dump(mode="json"),
                "scene_package": scene_package.model_dump(mode="json"),
                "preflight": result.model_dump(mode="json"),
            })
        return tuple(snapshots)

    def _resolve_provider_media(self, job: ExecutionJob) -> dict[str, Any]:
        package = dict(job.input_snapshot["prompt_package"])
        scene_context = ()
        if package.get("scene_bindings"):
            scene_context = self._verify_scene_bindings(
                package, tenant_id=job.tenant_id, project_id=job.project_id
            )
            pinned_context = job.input_snapshot.get("scene_context") or []
            if len(pinned_context) != len(scene_context):
                raise ExecutionRejectedError("scene context changed after the generation job was authorized")
            for pinned, current in zip(pinned_context, scene_context):
                if pinned.get("scene_revision") != current.get("scene_revision"):
                    raise ExecutionRejectedError("scene revision changed after the generation job was authorized")

        reference_ids = self._reference_ids(package)
        scene_media: dict[str, dict[str, Any]] = {}
        if scene_context:
            if self.media_resolver is None:
                raise ExecutionRejectedError("provider media resolver is required for scene reference images")
            resolve_scene = getattr(self.media_resolver, "resolve_scene", None)
            if not callable(resolve_scene):
                raise ExecutionRejectedError("provider media resolver does not support approved scene references")
            from .scene_continuity import ScenePackage, ShotSceneBinding
            now = datetime.now(timezone.utc)
            scene_reference_groups = []
            for snapshot in scene_context:
                binding = ShotSceneBinding.model_validate(snapshot["binding"])
                scene_package = ScenePackage.model_validate(snapshot["scene_package"])
                version = next(
                    item for item in scene_package.versions
                    if item.scene_version_id == binding.scene_version_id
                )
                selected_ids = list(binding.selected_reference_asset_ids)
                if version.master_reference_asset_id and version.master_reference_asset_id not in selected_ids:
                    selected_ids.insert(0, version.master_reference_asset_id)
                resolved_refs = []
                for asset_id in selected_ids:
                    reference = next(
                        (item for item in scene_package.reference_assets if item.asset_id == asset_id),
                        None,
                    )
                    if reference is None or reference.approval != "approved":
                        raise ExecutionRejectedError("selected scene reference is missing or not approved")
                    media = resolve_scene(
                        reference_id=reference.content_sha256,
                        tenant_id=job.tenant_id, project_id=job.project_id,
                        scene_id=binding.scene_id, scene_version_id=binding.scene_version_id,
                        scene_revision=snapshot["scene_revision"],
                    )
                    parsed = urlparse(media.uri)
                    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
                        raise ExecutionRejectedError("scene media resolver must return an HTTPS URL")
                    if media.reference_id != reference.content_sha256 or media.content_sha256 != reference.content_sha256:
                        raise ExecutionRejectedError("scene media resolver returned a mismatched content hash")
                    if media.mime_type not in {"image/jpeg", "image/png", "image/webp"}:
                        raise ExecutionRejectedError("scene media resolver returned an unsupported image MIME type")
                    if media.expires_at.tzinfo is None or media.expires_at <= now:
                        raise ExecutionRejectedError("scene provider media URL is expired or has no timezone")
                    resolved = {
                        "reference_id": media.reference_id, "uri": media.uri,
                        "mime_type": media.mime_type, "content_sha256": media.content_sha256,
                        "expires_at": media.expires_at.isoformat(),
                        "asset_id": asset_id, "role": reference.role,
                        "viewpoint": reference.viewpoint,
                    }
                    scene_media[media.reference_id] = resolved
                    resolved_refs.append(resolved)
                scene_reference_groups.append({
                    "shot_id": binding.shot_id, "scene_id": binding.scene_id,
                    "scene_version_id": binding.scene_version_id,
                    "references": resolved_refs,
                })
            package["resolved_scene_references"] = scene_reference_groups

        if not reference_ids and not scene_media:
            return package
        if self.media_resolver is None:
            raise ExecutionRejectedError("provider media resolver is not configured")
        context = job.input_snapshot.get("asset_context") or {}
        snapshot_id = package.get("asset_snapshot_id")
        snapshot_version = package.get("asset_snapshot_version")
        snapshot_sha256 = package.get("asset_snapshot_sha256")
        if reference_ids:
            if not snapshot_id or not snapshot_version or not snapshot_sha256:
                raise ExecutionRejectedError("asset snapshot identity/hash is missing from the immutable job")
            if context.get("tenant_id") != job.tenant_id or context.get("project_id") != job.project_id:
                raise ExecutionRejectedError("asset media context does not match the job tenant/project")
        resolved_by_id: dict[str, dict[str, Any]] = {}
        shot_reference_ids = {
            reference.get("content_sha256")
            for manifest in self._shot_manifests(package)
            for reference in manifest.get("references", ())
        }
        now = datetime.now(timezone.utc)
        for reference_id in reference_ids:
            media = self.media_resolver.resolve(
                reference_id=reference_id, tenant_id=job.tenant_id,
                project_id=job.project_id, asset_snapshot_id=snapshot_id,
                asset_snapshot_version=snapshot_version,
                asset_snapshot_sha256=snapshot_sha256,
            )
            parsed = urlparse(media.uri)
            if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
                raise ExecutionRejectedError("provider media resolver must return an HTTPS URL")
            if media.reference_id != reference_id:
                raise ExecutionRejectedError("provider media resolver returned a mismatched reference")
            if media.mime_type not in {"image/jpeg", "image/png", "image/webp"}:
                raise ExecutionRejectedError("provider media resolver returned an unsupported image MIME type")
            if len(media.content_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in media.content_sha256.lower()):
                raise ExecutionRejectedError("provider media resolver returned an invalid SHA-256 digest")
            if reference_id in shot_reference_ids and media.content_sha256 != reference_id:
                raise ExecutionRejectedError("provider media content hash does not match the pinned reference ID")
            expiry = media.expires_at
            if expiry.tzinfo is None or expiry <= now:
                raise ExecutionRejectedError("provider media URL is expired or has no timezone")
            resolved_by_id[reference_id] = {
                "reference_id": reference_id, "uri": media.uri,
                "mime_type": media.mime_type, "content_sha256": media.content_sha256,
                "expires_at": expiry.isoformat(),
            }
        combined_media = {**scene_media, **resolved_by_id}
        package["resolved_media"] = list(combined_media.values())
        shot_manifests = []
        for manifest in self._shot_manifests(package):
            item = dict(manifest)
            item["resolved_references"] = [
                {**reference, "provider_media": resolved_by_id[reference["content_sha256"]]}
                for reference in manifest.get("references", ())
            ]
            shot_manifests.append(item)
        if shot_manifests:
            package["shot_control_manifests"] = shot_manifests
        return package

    def create_job(self, execution_plan: dict[str, Any], *, route: str, idempotency_key: str,
                   user_authorized: bool, max_attempts: int = 3) -> tuple[ExecutionJob, bool]:
        """Reject legacy boolean authorization; use the receipt-based API instead."""
        if user_authorized is not True:
            raise AuthorizationError("explicit user authorization is required before creating a generation job")
        raise ExecutionRejectedError(
            "boolean authorization is deprecated; use issue_authorization and create_authorized_job"
        )


    def _verify_provider_capabilities(self, package: dict[str, Any], route: str) -> None:
        """When a typed registry is installed, bind compiled prompts to its server declaration."""
        capability_lookup = getattr(self.providers, "capabilities_for", None)
        if capability_lookup is None:
            return  # Backward-compatible custom provider maps; deployment may enforce a registry.
        try:
            capabilities = capability_lookup(package.get("provider_id"), package.get("model_id"))
        except KeyError as exc:
            raise ExecutionRejectedError("provider/model capability declaration is not registered") from exc
        if package.get("capability_version") != capabilities.capability_version:
            raise ExecutionRejectedError("compiled provider capability version is stale or untrusted")
        if route not in capabilities.supported_modes:
            raise ExecutionRejectedError(f"registered provider does not support the {route} route")

    @staticmethod
    def _require_scope(principal: ExecutionPrincipal, scope: str) -> None:
        if scope not in principal.scopes:
            raise AuthorizationError(f"missing required execution scope: {scope}")

    @staticmethod
    def _canonical_hash(value: dict[str, Any]) -> str:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @staticmethod
    def _trusted_revision(revision_store, revision_id: str):
        record = revision_store.get_revision(revision_id)
        if record.status not in {"approved", "locked"}:
            raise ExecutionRejectedError("only approved or locked Director revisions may be executed")
        if not revision_store.verify_integrity(revision_id):
            raise ExecutionRejectedError("Director revision content hash verification failed")
        return record

    def issue_authorization(self, execution_plan: dict[str, Any], *,
            revision_store, revision_id: str, route: str,
            ttl_seconds: int = 300, principal: ExecutionPrincipal) -> dict[str, Any]:
        self._require_scope(principal, "execution:create")
        if not 1 <= ttl_seconds <= 900:
            raise ValueError("a receipt TTL between 1 and 900 seconds is required")
        revision = self._trusted_revision(revision_store, revision_id)
        plan = execution_plan.get("plan") or {}
        if plan.get("intent_revision_id") != revision.revision_id:
            raise ExecutionRejectedError("execution plan is not compiled from the requested Director revision")
        if plan.get("intent_sha256") != revision.content_sha256:
            raise ExecutionRejectedError("execution plan Director revision hash does not match trusted storage")
        if execution_plan.get("compilation_blocked") or execution_plan.get("requires_director_review"):
            raise ExecutionRejectedError("execution plan is blocked or requires additional Director review")
        routes = execution_plan.get("routes") or []
        selected = next((r for r in routes if r.get("route") == route), None)
        if selected is None or not selected.get("enabled") or not selected.get("prompt_package"):
            raise ExecutionRejectedError(f"route {route!r} is not enabled with a prompt package")
        package = selected["prompt_package"]
        self._require_media_resolver(package)
        self._verify_authoritative_asset_snapshot(package, principal)
        scene_context = self._verify_scene_bindings(package, tenant_id=principal.tenant_id, project_id=principal.project_id)
        scene_context_sha256 = self._canonical_hash(list(scene_context)) if scene_context else None
        self._verify_provider_capabilities(package, route)
        provider_id, model_id = package.get("provider_id"), package.get("model_id")
        provider = self._provider_for(provider_id, model_id)
        if not provider_id or not model_id or provider is None or provider.model_id != model_id:
            raise ExecutionRejectedError("registered provider/model does not match the compiled prompt package")
        if package.get("intent_revision_id") != revision.revision_id or package.get("intent_sha256") != revision.content_sha256:
            raise ExecutionRejectedError("prompt package revision binding does not match trusted Director storage")
        plan_hash = self._canonical_hash(execution_plan)
        estimated_cost = package.get("estimated_cost")
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        receipt = self.store.issue_authorization_receipt(
            user_id=principal.user_id, revision_id=revision.revision_id,
            revision_sha256=revision.content_sha256, plan_sha256=plan_hash,
            route=route, provider_id=provider_id, model_id=model_id,
            estimated_cost=estimated_cost, expires_at=expires_at,
            tenant_id=principal.tenant_id, project_id=principal.project_id,
            scene_context_sha256=scene_context_sha256)
        return {"receipt": receipt, "expires_at": expires_at.isoformat(),
            "scene_context_sha256": scene_context_sha256,
                "plan_sha256": plan_hash, "estimated_cost": estimated_cost,
                "route": route, "provider_id": provider_id, "model_id": model_id}

    def create_authorized_job(self, execution_plan: dict[str, Any], *,
            revision_store, revision_id: str, principal: ExecutionPrincipal, receipt: str,
            route: str, idempotency_key: str, max_attempts: int = 3):
        self._require_scope(principal, "execution:create")
        revision = self._trusted_revision(revision_store, revision_id)
        plan = execution_plan.get("plan") or {}
        if plan.get("intent_revision_id") != revision.revision_id or plan.get("intent_sha256") != revision.content_sha256:
            raise ExecutionRejectedError("execution plan no longer matches the trusted Director revision")
        if execution_plan.get("compilation_blocked") or execution_plan.get("requires_director_review"):
            raise ExecutionRejectedError("execution plan is blocked or requires additional Director review")
        selected = next((r for r in (execution_plan.get("routes") or []) if r.get("route") == route), None)
        if selected is None or not selected.get("enabled") or not selected.get("prompt_package"):
            raise ExecutionRejectedError(f"route {route!r} is not enabled with a prompt package")
        package = selected["prompt_package"]
        self._require_media_resolver(package)
        self._verify_authoritative_asset_snapshot(package, principal)
        scene_context = self._verify_scene_bindings(
            package, tenant_id=principal.tenant_id, project_id=principal.project_id
        )
        scene_context_sha256 = self._canonical_hash(list(scene_context)) if scene_context else None
        self._verify_provider_capabilities(package, route)
        provider_id, model_id = package.get("provider_id"), package.get("model_id")
        provider = self._provider_for(provider_id, model_id)
        if provider is None or provider.model_id != model_id:
            raise ExecutionRejectedError("registered provider/model does not match the compiled prompt package")
        if package.get("intent_revision_id") != revision.revision_id or package.get("intent_sha256") != revision.content_sha256:
            raise ExecutionRejectedError("prompt package revision binding does not match trusted Director storage")
        plan_hash = self._canonical_hash(execution_plan)
        snapshot = {"execution_plan": execution_plan, "route": route,
                    "prompt_package": package, "director_revision_id": revision.revision_id,
                    "director_revision_sha256": revision.content_sha256,
                    "celstudio_asset_manifest": execution_plan.get("_cinestage_asset_manifest"),
                    "asset_context": {"tenant_id": principal.tenant_id,
                                      "project_id": principal.project_id},
                    "scene_context": list(scene_context)}
        return self.store.create_job_with_receipt(
            receipt=receipt, user_id=principal.user_id, revision_id=revision.revision_id,
            revision_sha256=revision.content_sha256, plan_sha256=plan_hash,
            idempotency_key=idempotency_key, route=route, provider_id=provider_id,
            model_id=model_id, input_snapshot=snapshot, max_attempts=max_attempts,
            estimated_cost=package.get("estimated_cost"), tenant_id=principal.tenant_id,
            project_id=principal.project_id, scene_context_sha256=scene_context_sha256)

    def cancel_job(self, job_id: str, *, principal: ExecutionPrincipal) -> ExecutionJob:
        self._require_scope(principal, "execution:cancel")
        job = self.store.request_cancel_scoped(
            job_id, tenant_id=principal.tenant_id, project_id=principal.project_id)
        provider_cancel_error = None
        if job.provider_job_id:
            provider = self._provider_for(job.provider_id, job.model_id)
            if provider is None:
                provider_cancel_error = f"provider {job.provider_id!r} is not registered"
            else:
                try:
                    provider.cancel(job.provider_job_id)
                except Exception as exc:
                    provider_cancel_error = f"{type(exc).__name__}: {exc}"
        return self.store.finalize_cancel(job_id, error=provider_cancel_error)

    def get_job(self, job_id: str, *, principal: ExecutionPrincipal) -> ExecutionJob:
        self._require_scope(principal, "execution:read")
        return self.store.get_job_scoped(
            job_id, tenant_id=principal.tenant_id, project_id=principal.project_id)

    def list_job_events(self, job_id: str, *, principal: ExecutionPrincipal) -> tuple[dict[str, Any], ...]:
        self._require_scope(principal, "execution:read")
        return self.store.list_job_events_scoped(
            job_id, tenant_id=principal.tenant_id, project_id=principal.project_id)

    def list_jobs(self, *, principal: ExecutionPrincipal, limit: int = 100) -> tuple[ExecutionJob, ...]:
        self._require_scope(principal, "execution:read")
        return self.store.list_jobs_scoped(
            tenant_id=principal.tenant_id, project_id=principal.project_id, limit=limit)

    def run_one(self, worker_id: str, *, lease_seconds: int = 120,
                poll_delay_seconds: int = 5) -> ExecutionJob | None:
        job = self.store.claim_next(worker_id, lease_seconds)
        if job is None:
            return None
        provider = self._provider_for(job.provider_id, job.model_id)
        if provider is None:
            return self.store.finish_attempt(
                job.job_id, worker_id, success=False, error=f"provider {job.provider_id!r} is not registered")
        provider_job_id = job.provider_job_id
        if not provider_job_id:
            try:
                with LeaseHeartbeat(self.store, job.job_id, worker_id, lease_seconds):
                    provider_package = self._resolve_provider_media(job)
                    submission = provider.submit(
                        route=job.route,
                        prompt_package=provider_package,
                        idempotency_key=job.idempotency_key)
                provider_job_id = submission.provider_job_id
                self.store.record_submission(
                    job.job_id, worker_id, provider_job_id, submission.estimated_cost)
            except Exception as exc:
                return self.store.finish_attempt(
                    job.job_id, worker_id, success=False,
                    error=f"submit {type(exc).__name__}: {exc}")

        try:
            with LeaseHeartbeat(self.store, job.job_id, worker_id, lease_seconds):
                status = provider.poll(provider_job_id)
        except Exception as exc:
            # Poll transport errors do not mean the generation failed. Keep the same
            # provider job and generation attempt; retry polling on a later worker tick.
            return self.store.schedule_poll(
                job.job_id, worker_id, provider_job_id=provider_job_id,
                delay_seconds=poll_delay_seconds,
                error=f"poll {type(exc).__name__}: {exc}")
        if status.state in ("queued", "running"):
            return self.store.schedule_poll(
                job.job_id, worker_id, provider_job_id=provider_job_id,
                delay_seconds=poll_delay_seconds)
        if status.state == "succeeded":
            return self.store.finish_attempt(
                job.job_id, worker_id, success=True, provider_job_id=provider_job_id,
                output=status.output, actual_cost=status.actual_cost)
        return self.store.finish_attempt(
            job.job_id, worker_id, success=False, provider_job_id=provider_job_id,
            error=status.error or "provider failed", actual_cost=status.actual_cost)
