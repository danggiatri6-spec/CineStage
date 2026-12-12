"""HTTP boundary for Director Core, CelStudio, and project assets."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import os
import uuid
from typing import Callable, Mapping
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

from .compiler_models import AssetSnapshot, CompilationRequest, DirectorExecutionPlan, ProviderCapabilities
from .models import DirectorIntent
from .plan_compiler import DirectorPlanCompilationError, compile_director_plan
from .validation import validate_director_intent
from .revisions import RevisionStore
from cinestage.execution.http_api import router as execution_router
from cinestage.celstudio.http_api import router as celstudio_router, series_router as celstudio_series_router
from cinestage.assets.http_api import router as assets_router
from cinestage.assets.media import AssetMediaStore
from cinestage.assets.repository import AssetBibleRepository
from cinestage.celstudio.manifest_repository import CelStudioAssetManifestRepository
from cinestage.execution.providers import ProviderRegistry, GenerationProvider
from cinestage.execution.comfyui_provider import ComfyUIProvider
from cinestage.execution.ltx_provider import LtxVideoProvider
from cinestage.execution.first_frame_approval_store import FirstFrameApprovalStore
from cinestage.execution.first_frame_composer import FirstFrameRequest, FrameReference
from cinestage.execution.generated_video_api import GeneratedVideoReader, router as generated_video_router
from cinestage.execution.principal import ExecutionPrincipal, require_execution_principal

def require_director_compile_principal(
    principal: ExecutionPrincipal = Depends(require_execution_principal),
) -> ExecutionPrincipal:
    if "director:compile" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: director:compile")
    return principal



class FirstFrameReferenceSelection(BaseModel):
    """Untrusted browser selection; the server resolves every media/security field."""
    model_config = ConfigDict(extra="forbid")
    reference_id: str = Field(min_length=1, max_length=256)


class FirstFrameReviewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bible_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    episode_id: str = Field(min_length=1)
    shot_id: str = Field(min_length=1)
    references: tuple[FirstFrameReferenceSelection, ...] = Field(min_length=2)
    composition_instruction: str = Field(min_length=1, max_length=8000)
    locked_facts: tuple[str, ...] = ()
    forbidden_changes: tuple[str, ...] = ()
    aspect_ratio: str = "16:9"
    width: int = Field(default=1280, ge=256, le=4096)
    height: int = Field(default=720, ge=256, le=4096)


class FirstFrameVideoAuthorizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    execution_plan: dict
    revision_id: str = Field(min_length=1)
    ttl_seconds: int = Field(default=300, ge=1, le=900)
    asset_manifest_revision: int | None = Field(default=None, ge=1)

class DirectorRevisionPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bible_id: str = Field(min_length=1)
    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    mode: str = "video"
    duration_seconds: float | None = Field(default=None, gt=0)
    fps: float | None = Field(default=None, gt=0)
    aspect_ratio: str = "16:9"
    resolution: str = "1080p"
    keyframe_count: int = Field(default=1, ge=1, le=120)
    include_animation_stage: bool = False


class CompileDirectorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: DirectorIntent
    asset_snapshot: AssetSnapshot
    provider_capabilities: ProviderCapabilities
    compilation_request: CompilationRequest


def configure_revision_store(app: FastAPI, store: RevisionStore) -> None:
    """Install the durable tenant-scoped Director revision store."""
    if not isinstance(store, RevisionStore):
        raise TypeError("store must be a RevisionStore")
    app.state.revision_store = store


def configure_celstudio_projects(app: FastAPI, projects: Mapping[str, str | Path], adapter=None) -> None:
    """Register trusted project IDs and roots for the local CelStudio API."""
    normalized = {}
    for project_id, root in projects.items():
        if not isinstance(project_id, str) or not project_id or "/" in project_id or "\\" in project_id:
            raise ValueError("CelStudio project IDs must be non-empty path-safe strings")
        path = Path(root).expanduser().resolve()
        if not path.is_dir() or not (path / "script.json").is_file():
            raise ValueError(f"Not a CelStudio project directory: {path}")
        normalized[project_id] = path
    if adapter is None:
        from cinestage.celstudio.native import NativeCelStudioAdapter
        adapter = NativeCelStudioAdapter.from_installed_runtime()
    app.state.celstudio_projects = normalized
    app.state.celstudio_adapter = adapter



def configure_celstudio_series(app: FastAPI, series: Mapping[str, str | Path], adapter=None) -> None:
    """Register trusted CelStudio Series roots for native Series/Episode routes."""
    normalized = {}
    for series_id, root in series.items():
        if not isinstance(series_id, str) or not series_id or "/" in series_id or "\\" in series_id:
            raise ValueError("CelStudio Series IDs must be non-empty path-safe strings")
        path = Path(root).expanduser().resolve()
        if not path.is_dir() or not (path / "series.json").is_file():
            raise ValueError(f"Not a CelStudio Series directory: {path}")
        normalized[series_id] = path
    if adapter is None:
        adapter = getattr(app.state, "celstudio_adapter", None)
    if adapter is None:
        from cinestage.celstudio.native import NativeCelStudioAdapter
        adapter = NativeCelStudioAdapter.from_installed_runtime()
    from cinestage.celstudio.storage import LocalSeriesWorkspaceProvider
    app.state.celstudio_series = normalized
    app.state.celstudio_workspace_provider = LocalSeriesWorkspaceProvider(normalized)
    app.state.celstudio_adapter = adapter

def configure_asset_services(
    app: FastAPI, *, repository: AssetBibleRepository, media_store: AssetMediaStore,
    provider_media_public_base_url: str | None = None,
    provider_media_signing_secret: bytes | None = None,
    provider_media_ttl_seconds: int = 300,
    celstudio_manifest_repository: CelStudioAssetManifestRepository | None = None,
) -> None:
    """Install trusted asset persistence and media adapters during server bootstrap.

    Authenticator setup remains independent and mandatory: all asset routes still
    require a trusted ExecutionPrincipal and explicit asset scopes.
    """
    from cinestage.assets.service import AssetMediaService
    from cinestage.assets.signed_media import SignedAssetMediaResolver
    if (provider_media_public_base_url is None) != (provider_media_signing_secret is None):
        raise ValueError("provider media public URL and signing secret must be configured together")
    app.state.asset_bible_repository = repository
    if celstudio_manifest_repository is not None:
        app.state.celstudio_asset_manifest_repository = celstudio_manifest_repository
    app.state.asset_media_service = AssetMediaService(media_store)
    app.state.provider_media_resolver = (
        SignedAssetMediaResolver(
            repository=repository, media_store=media_store,
            public_base_url=provider_media_public_base_url,
            signing_secret=provider_media_signing_secret,
            ttl_seconds=provider_media_ttl_seconds,
        ) if provider_media_public_base_url is not None else None
    )
    # Install the default first-frame reference resolver when the signed provider
    # media gateway is configured. Deployments may replace it with a cloud-native
    # resolver, but browser-supplied media metadata is never accepted.
    if app.state.provider_media_resolver is not None and (
        app.state.first_frame_reference_authorizer is None
        or getattr(app.state, "first_frame_reference_authorizer_is_default", False)
    ):
        def resolve_first_frame_reference(principal, bible_id, selection):
            resolver = app.state.provider_media_resolver
            bible = repository.get(
                tenant_id=principal.tenant_id,
                project_id=principal.project_id,
                bible_id=bible_id,
            )
            matches = []
            for asset in bible.assets:
                version = asset.active_version
                if version is None:
                    continue
                reference = next((item for item in version.reference_images
                                  if item.reference_id == selection.reference_id), None)
                if reference is not None:
                    matches.append((asset, version, reference))
            if len(matches) != 1:
                raise ValueError("reference is not uniquely bound to an active project asset")
            asset, version, reference = matches[0]
            if not version.approved or not reference.approved:
                raise ValueError("reference asset version and image must both be approved")
            if reference.asset_version_id != version.version_id:
                raise ValueError("reference asset-version binding is invalid")
            media = resolver.resolve_reference(
                reference_id=reference.reference_id,
                tenant_id=principal.tenant_id,
                project_id=principal.project_id,
                bible_id=bible_id,
            )
            return FrameReference(
                reference_id=reference.reference_id,
                asset_id=asset.asset_id,
                asset_version_id=version.version_id,
                role=reference.role.value,
                content_sha256=media.content_sha256,
                uri=media.uri,
                approved=True,
            )
        app.state.first_frame_reference_authorizer = resolve_first_frame_reference
        app.state.first_frame_reference_authorizer_is_default = True
    elif app.state.provider_media_resolver is None and getattr(
        app.state, "first_frame_reference_authorizer_is_default", False
    ):
        app.state.first_frame_reference_authorizer = None
        app.state.first_frame_reference_authorizer_is_default = False
    # If execution services were installed first, wire the exact same resolver
    # into the worker-facing service. A worker process must configure its own
    # resolver with the same repository, media store, public origin, and secret.
    execution_service = getattr(app.state, "execution_service", None)
    if execution_service is not None:
        execution_service.media_resolver = app.state.provider_media_resolver
        execution_service.asset_bible_repository = repository




def configure_generated_video_store(app: FastAPI, store: GeneratedVideoReader) -> None:
    """Install a local or cloud durable video reader for scoped retrieval."""
    if not callable(getattr(store, "read_video", None)):
        raise TypeError("store must implement read_video(content_sha256)")
    app.state.generated_video_store = store


def configure_generation_provider(
    app: FastAPI, provider: GenerationProvider, capabilities: ProviderCapabilities,
) -> None:
    """Register one provider/model pair in the authoritative application registry."""
    registry = getattr(app.state, "generation_provider_registry", None)
    if not isinstance(registry, ProviderRegistry):
        registry = ProviderRegistry()
    registry.register(provider, capabilities)
    configure_generation_providers(app, registry)


def configure_comfyui_provider(
    app: FastAPI, provider: ComfyUIProvider, capabilities: ProviderCapabilities,
) -> None:
    """Install a preconfigured ComfyUI provider in the same registry used by execution."""
    if not isinstance(provider, ComfyUIProvider):
        raise TypeError("provider must be a ComfyUIProvider")
    if capabilities.provider_id != "comfyui" or capabilities.model_id != provider.model_id:
        raise ValueError("ComfyUI provider and capability declaration must identify the same model")
    configure_generation_provider(app, provider, capabilities)


def configure_first_frame_composer(app: FastAPI, composer) -> None:
    """Install the reviewed multi-reference renderer/composer during worker bootstrap.

    The composer must expose prepare(request, review_id=...). This is intentionally
    deployment-injected: no default ComfyUI graph or custom node is assumed.
    """
    if not callable(getattr(composer, "prepare", None)):
        raise TypeError("composer must implement prepare(request, review_id=...)")
    app.state.first_frame_composer = composer


def configure_first_frame_reference_authorizer(
    app: FastAPI, authorizer: Callable[[ExecutionPrincipal, str, FirstFrameReferenceSelection], FrameReference],
) -> None:
    """Install a trusted resolver for approved, version-pinned source references."""
    if not callable(authorizer):
        raise TypeError("authorizer must be callable")
    app.state.first_frame_reference_authorizer = authorizer
    app.state.first_frame_reference_authorizer_is_default = False


def configure_first_frame_approval_store(app: FastAPI, store: FirstFrameApprovalStore) -> None:
    """Install the durable approval ledger used by composite-first-frame providers."""
    if not callable(getattr(store, "verify_descriptor", None)) or not callable(getattr(store, "approve", None)):
        raise TypeError("store must implement approve and verify_descriptor")
    app.state.first_frame_approval_store = store


def configure_ltx_provider(
    app: FastAPI, provider: LtxVideoProvider, capabilities: ProviderCapabilities,
) -> None:
    """Install LTX in the authoritative registry shared by compilation and execution."""
    if not isinstance(provider, LtxVideoProvider):
        raise TypeError("provider must be an LtxVideoProvider")
    if capabilities.provider_id != provider.provider_id or capabilities.model_id != provider.model_id:
        raise ValueError("LTX provider and capability declaration must identify the same model")
    if "video" not in capabilities.supported_modes:
        raise ValueError("LTX capability declaration must include video mode")
    approval_store = getattr(app.state, "first_frame_approval_store", None)
    provider.first_frame_approval_verifier = (
        approval_store.verify_approved_reference if approval_store is not None else None
    )
    configure_generation_provider(app, provider, capabilities)


def configure_generation_providers(app: FastAPI, registry: ProviderRegistry) -> None:
    """Install the same server-side provider registry used by compilation and execution."""
    if not isinstance(registry, ProviderRegistry):
        raise TypeError("registry must be a ProviderRegistry with declared model capabilities")
    app.state.generation_provider_registry = registry
    execution_service = getattr(app.state, "execution_service", None)
    if execution_service is not None:
        execution_service.providers = registry

def create_app() -> FastAPI:
    app = FastAPI(title="CineStage Director Core API", version="0.3.0")
    app.state.celstudio_projects = {}
    app.state.celstudio_series = {}
    app.state.celstudio_adapter = None
    app.state.asset_bible_repository = None
    app.state.celstudio_asset_manifest_repository = None
    app.state.asset_media_service = None
    app.state.provider_media_resolver = None
    app.state.generated_video_store = None
    app.state.first_frame_approval_store = None
    app.state.first_frame_composer = None
    app.state.first_frame_reference_authorizer = None
    app.state.first_frame_reference_authorizer_is_default = False
    app.state.revision_store = None
    app.state.execution_authenticator = None
    app.state.generation_provider_registry = ProviderRegistry()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "cinestage-director-core"}

    @app.post("/api/v1/first-frames/reviews")
    def create_first_frame_review(
        payload: FirstFrameReviewCreateRequest,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "first_frame:compose" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: first_frame:compose")
        if payload.project_id != principal.project_id:
            raise HTTPException(status_code=404, detail="project not found")
        composer = app.state.first_frame_composer
        store = app.state.first_frame_approval_store
        authorizer = app.state.first_frame_reference_authorizer
        if composer is None or store is None or authorizer is None:
            raise HTTPException(status_code=503, detail="first-frame composer, asset authorizer and approval store must be configured")
        review_id = str(uuid.uuid4())
        try:
            trusted_references = []
            selected_ids = [item.reference_id for item in payload.references]
            if len(selected_ids) != len(set(selected_ids)):
                raise ValueError("reference_id values must be unique")
            for selection in payload.references:
                # The authorizer receives only an opaque reference ID. It must resolve
                # tenant/project ownership, active version, approval, URI and digest
                # from trusted server-side asset records, never from browser metadata.
                trusted = FrameReference.model_validate(authorizer(principal, payload.bible_id, selection))
                if trusted.reference_id != selection.reference_id or not trusted.approved:
                    raise ValueError("source reference is not authorized for this project")
                trusted_references.append(trusted)
            trusted_payload = FirstFrameRequest(
                project_id=payload.project_id,
                episode_id=payload.episode_id,
                shot_id=payload.shot_id,
                references=tuple(trusted_references),
                composition_instruction=payload.composition_instruction,
                locked_facts=payload.locked_facts,
                forbidden_changes=payload.forbidden_changes,
                aspect_ratio=payload.aspect_ratio,
                width=payload.width,
                height=payload.height,
            )
            review = composer.prepare(trusted_payload, review_id=review_id)
            store.save_pending_review(
                review, tenant_id=principal.tenant_id,
                created_at=datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            raise HTTPException(status_code=422, detail="first-frame composition failed") from exc
        return review.model_dump(mode="json")

    @app.get("/api/v1/first-frames/reviews/{review_id}")
    def get_first_frame_review(
        review_id: str,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "first_frame:compose" not in principal.scopes and "first_frame:approve" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing first-frame review scope")
        store = app.state.first_frame_approval_store
        if store is None:
            raise HTTPException(status_code=503, detail="first-frame approval store is not configured")
        review = store.get_review(tenant_id=principal.tenant_id, review_id=review_id)
        if review is None or review.project_id != principal.project_id:
            raise HTTPException(status_code=404, detail="first-frame review not found")
        return review.model_dump(mode="json")

    @app.post("/api/v1/first-frames/reviews/{review_id}/approve")
    def approve_first_frame_review(
        review_id: str,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "first_frame:approve" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: first_frame:approve")
        store = app.state.first_frame_approval_store
        if store is None:
            raise HTTPException(status_code=503, detail="first-frame approval store is not configured")
        review = store.get_pending_review(tenant_id=principal.tenant_id, review_id=review_id)
        if review is None or review.project_id != principal.project_id:
            raise HTTPException(status_code=404, detail="pending first-frame review not found")
        try:
            descriptor = store.approve(
                review, tenant_id=principal.tenant_id, reviewer_id=principal.user_id,
                approved_at=datetime.now(timezone.utc).isoformat(),
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail="first-frame review is no longer approvable") from exc
        return descriptor

    @app.post("/api/v1/first-frames/reviews/{review_id}/video-authorization")
    def authorize_first_frame_video(
        review_id: str,
        payload: FirstFrameVideoAuthorizationRequest,
        request: Request,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "first_frame:use" not in principal.scopes or "execution:create" not in principal.scopes:
            raise HTTPException(status_code=403, detail="first_frame:use and execution:create scopes are required")
        store = app.state.first_frame_approval_store
        if store is None:
            raise HTTPException(status_code=503, detail="first-frame approval store is not configured")
        approved = store.get_approved_reference(
            tenant_id=principal.tenant_id, project_id=principal.project_id, review_id=review_id,
        )
        if approved is None:
            raise HTTPException(status_code=404, detail="approved first-frame review not found")
        bound = dict(payload.execution_plan)
        director_plan = bound.get("plan") or {}
        if director_plan.get("shot_id") != approved["shot_id"]:
            raise HTTPException(status_code=409, detail="approved first frame belongs to a different Director shot")
        service = getattr(app.state, "execution_service", None)
        revisions = getattr(app.state, "revision_store", None)
        if service is None or revisions is None:
            raise HTTPException(status_code=503, detail="execution services are not configured")
        try:
            trusted_revision = revisions.get_revision(payload.revision_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Director revision not found") from exc
        if trusted_revision.status not in {"approved", "locked"} or not revisions.verify_integrity(payload.revision_id):
            raise HTTPException(status_code=409, detail="Director revision is not approved or its integrity check failed")
        if trusted_revision.tenant_id != principal.tenant_id or trusted_revision.content.get("project_id") != principal.project_id:
            raise HTTPException(status_code=404, detail="Director revision not found in this project")
        if trusted_revision.content.get("shot_id") != approved["shot_id"]:
            raise HTTPException(status_code=409, detail="approved first frame does not belong to the trusted Director revision shot")
        if payload.asset_manifest_revision is not None:
            from cinestage.execution.http_api import _bind_asset_manifest
            bound = _bind_asset_manifest(request, bound, principal, payload.asset_manifest_revision)
        routes = bound.get("routes") or []
        video_index = next((i for i, item in enumerate(routes) if isinstance(item, dict) and item.get("route") == "video"), None)
        if video_index is None:
            raise HTTPException(status_code=422, detail="execution plan has no video route")
        selected = dict(routes[video_index])
        package = selected.get("prompt_package")
        if not isinstance(package, dict) or not selected.get("enabled"):
            raise HTTPException(status_code=422, detail="execution plan has no enabled video prompt package")
        if package.get("provider_id") != "ltx" or not str(package.get("model_id", "")).startswith("ltx-2-5-"):
            raise HTTPException(status_code=422, detail="approved first-frame submission requires a registered LTX model")
        if package.get("approved_first_frame") is not None:
            raise HTTPException(status_code=422, detail="client-supplied approved_first_frame is forbidden")
        package = dict(package)
        package["approved_first_frame"] = approved
        selected["prompt_package"] = package
        routes[video_index] = selected
        bound["routes"] = routes
        try:
            authorization = service.issue_authorization(
                bound, revision_store=revisions, revision_id=payload.revision_id,
                route="video", ttl_seconds=payload.ttl_seconds, principal=principal,
            )
        except Exception as exc:
            from cinestage.execution.service import AuthorizationError, ExecutionRejectedError
            if isinstance(exc, AuthorizationError):
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            if isinstance(exc, ExecutionRejectedError):
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            raise
        return {"execution_plan": bound, **authorization}

    @app.get("/api/v1/director/revisions")
    def list_director_revisions(
        shot_id: str | None = None,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "first_frame:use" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: first_frame:use")
        revisions = getattr(app.state, "revision_store", None)
        if revisions is None:
            raise HTTPException(status_code=503, detail="Director revision store is not configured")
        records = revisions.list_approved_revisions(
            tenant_id=principal.tenant_id, project_id=principal.project_id, shot_id=shot_id,
        )
        return {"revisions": [{
            "revision_id": item.revision_id,
            "intent_id": item.intent_id,
            "parent_revision_id": item.parent_revision_id,
            "status": item.status,
            "project_id": item.project_id,
            "shot_id": item.content.get("shot_id"),
            "scene_id": item.content.get("scene_id"),
            "created_at": item.created_at,
            "approved_at": item.approved_at,
            "locked_at": item.locked_at,
            "content_sha256": item.content_sha256,
        } for item in records]}

    @app.post("/api/v1/director/revisions")
    def create_director_revision(
        intent: DirectorIntent,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "director:write" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: director:write")
        if intent.project_id != principal.project_id:
            raise HTTPException(status_code=404, detail="project not found")
        revisions = getattr(app.state, "revision_store", None)
        if revisions is None:
            raise HTTPException(status_code=503, detail="Director revision store is not configured")
        try:
            record = revisions.create_revision(
                intent.model_dump(mode="json", exclude_none=True),
                created_by=principal.user_id,
                tenant_id=principal.tenant_id,
            )
        except Exception as exc:
            from .errors import DirectorIntentError
            if isinstance(exc, DirectorIntentError):
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            raise
        return {
            "revision_id": record.revision_id,
            "intent_id": record.intent_id,
            "status": record.status,
            "project_id": record.project_id,
            "shot_id": record.content.get("shot_id"),
            "content_sha256": record.content_sha256,
        }

    @app.get("/api/v1/director/provider-capabilities")
    def list_director_provider_capabilities(
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "director:compile" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: director:compile")
        registry = app.state.generation_provider_registry
        return {"capabilities": [
            item.model_dump(mode="json") for item in registry.capability_catalogue()
        ]}

    @app.post("/api/v1/director/revisions/{revision_id}/execution-plan")
    def compile_revision_execution_plan(
        revision_id: str,
        payload: DirectorRevisionPlanRequest,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "director:compile" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: director:compile")
        revisions = getattr(app.state, "revision_store", None)
        repository = getattr(app.state, "asset_bible_repository", None)
        registry = app.state.generation_provider_registry
        if revisions is None or repository is None:
            raise HTTPException(status_code=503, detail="Director revisions and Asset Bible services must be configured")
        try:
            record = revisions.get_revision(
                revision_id, tenant_id=principal.tenant_id, project_id=principal.project_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Director revision not found") from exc
        if record.status not in {"approved", "locked"} or not revisions.verify_integrity(revision_id):
            raise HTTPException(status_code=409, detail="Director revision is not approved or its integrity check failed")
        if payload.mode not in {"keyframe", "video", "hybrid"}:
            raise HTTPException(status_code=422, detail="mode must be keyframe, video, or hybrid")
        try:
            bible = repository.get(
                tenant_id=principal.tenant_id,
                project_id=principal.project_id,
                bible_id=payload.bible_id,
            )
            if bible.project_id != principal.project_id:
                raise ValueError("Asset Bible belongs to a different project")
            snapshot = AssetSnapshot.from_asset_bible(bible)
            capabilities = registry.capabilities_for(payload.provider_id, payload.model_id)
            intent = dict(record.content)
            shot_id = intent.get("shot_id")
            if not shot_id:
                raise ValueError("Director revision does not declare shot_id")
            compilation_request = CompilationRequest(
                mode=payload.mode,
                scene_id=intent.get("scene_id"),
                shot_id=shot_id,
                duration_seconds=payload.duration_seconds,
                fps=payload.fps,
                aspect_ratio=payload.aspect_ratio,
                resolution=payload.resolution,
                keyframe_count=payload.keyframe_count,
                include_animation_stage=payload.include_animation_stage,
            )
            result = compile_director_plan(
                intent, snapshot, capabilities, compilation_request,
                revision_status=record.status,
            )
        except KeyError as exc:
            raise HTTPException(status_code=422, detail="requested provider/model is not registered") from exc
        except Exception as exc:
            from .plan_compiler import DirectorPlanCompilationError
            if isinstance(exc, DirectorPlanCompilationError):
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            raise HTTPException(status_code=422, detail="Director execution plan compilation failed") from exc
        return result.model_dump(mode="json")

    @app.post("/api/v1/director/revisions/{revision_id}/approve")
    def approve_director_revision(
        revision_id: str,
        principal: ExecutionPrincipal = Depends(require_execution_principal),
    ):
        if "director:approve" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: director:approve")
        revisions = getattr(app.state, "revision_store", None)
        if revisions is None:
            raise HTTPException(status_code=503, detail="Director revision store is not configured")
        try:
            record = revisions.approve_revision(
                revision_id, approved_by=principal.user_id,
                tenant_id=principal.tenant_id, project_id=principal.project_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Director revision not found") from exc
        except Exception as exc:
            from .errors import DirectorIntentError
            if isinstance(exc, DirectorIntentError):
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            raise
        return {
            "revision_id": record.revision_id, "status": record.status,
            "approved_at": record.approved_at, "approved_by": record.approved_by,
        }

    @app.post("/api/v1/director/compile", response_model=DirectorExecutionPlan)
    def compile_endpoint(payload: CompileDirectorRequest, principal: ExecutionPrincipal = Depends(require_director_compile_principal)) -> DirectorExecutionPlan:
        findings = validate_director_intent(payload.intent.model_dump(mode="json", exclude_none=True))
        if findings:
            raise HTTPException(status_code=422, detail=[
                {"code": f.code, "path": f.path, "message": f.message} for f in findings
            ])
        try:
            return compile_director_plan(payload.intent, payload.asset_snapshot,
                payload.provider_capabilities, payload.compilation_request)
        except DirectorPlanCompilationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    app.include_router(execution_router)
    app.include_router(generated_video_router)
    app.include_router(celstudio_router)
    app.include_router(celstudio_series_router)
    app.include_router(assets_router)
    return app


app = create_app()


def create_app_from_env() -> FastAPI:
    """Create a production-oriented app with mandatory OIDC and explicit CORS origins.

    Infrastructure stores/providers remain deployment-injected; the factory does
    not silently substitute in-memory or unauthenticated cloud services.
    """
    from cinestage.execution.oidc import OIDCConfig, OIDCJWTAuthenticator

    issuer = os.environ.get("CINESTAGE_OIDC_ISSUER", "").strip()
    audience = os.environ.get("CINESTAGE_OIDC_AUDIENCE", "").strip()
    jwks_url = os.environ.get("CINESTAGE_OIDC_JWKS_URL", "").strip()
    if not issuer or not audience or not jwks_url:
        raise RuntimeError(
            "CINESTAGE_OIDC_ISSUER, CINESTAGE_OIDC_AUDIENCE and "
            "CINESTAGE_OIDC_JWKS_URL are required for production startup"
        )
    app = create_app()
    app.state.execution_authenticator = OIDCJWTAuthenticator(OIDCConfig(
        issuer=issuer, audience=audience, jwks_url=jwks_url,
        algorithms=tuple(filter(None, os.environ.get("CINESTAGE_OIDC_ALGORITHMS", "RS256").split(","))),
    ))
    origins = [item.strip() for item in os.environ.get("CINESTAGE_CORS_ORIGINS", "").split(",") if item.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Range", "If-Range"],
            expose_headers=["Accept-Ranges", "Content-Range", "Content-Length", "ETag"],
        )
    return app


def run() -> None:
    """Run the production-configured API server."""
    import uvicorn
    uvicorn.run(create_app_from_env(), host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))

