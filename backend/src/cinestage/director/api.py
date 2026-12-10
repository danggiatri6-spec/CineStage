"""HTTP boundary for Director Core, CelStudio, and project assets."""
from __future__ import annotations
from pathlib import Path
from typing import Mapping
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from .compiler_models import AssetSnapshot, CompilationRequest, DirectorExecutionPlan, ProviderCapabilities
from .models import DirectorIntent
from .plan_compiler import DirectorPlanCompilationError, compile_director_plan
from .validation import validate_director_intent
from cinestage.execution.http_api import router as execution_router
from cinestage.celstudio.http_api import router as celstudio_router, series_router as celstudio_series_router
from cinestage.assets.http_api import router as assets_router
from cinestage.assets.media import AssetMediaStore
from cinestage.assets.repository import AssetBibleRepository
from cinestage.scenes.http_api import router as scenes_router
from cinestage.celstudio.manifest_repository import CelStudioAssetManifestRepository
from cinestage.execution.providers import ProviderRegistry


class CompileDirectorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: DirectorIntent
    asset_snapshot: AssetSnapshot
    provider_capabilities: ProviderCapabilities
    compilation_request: CompilationRequest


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
    scene_media_store = getattr(app.state, "scene_media_store", None)
    if scene_media_store is not None and scene_media_store is not media_store:
        raise ValueError("scene references and Asset Bible references must share the same media store")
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
    # If execution services were installed first, wire the exact same resolver
    # into the worker-facing service. A worker process must configure its own
    # resolver with the same repository, media store, public origin, and secret.
    scene_repository = getattr(app.state, "scene_repository", None)
    if scene_repository is not None and app.state.provider_media_resolver is not None:
        app.state.provider_media_resolver.scene_repository = scene_repository
    execution_service = getattr(app.state, "execution_service", None)
    if execution_service is not None:
        execution_service.media_resolver = app.state.provider_media_resolver
        execution_service.asset_bible_repository = repository
        execution_service.scene_repository = scene_repository



def configure_generation_providers(app: FastAPI, registry: ProviderRegistry) -> None:
    """Install the same server-side provider registry used by compilation and execution."""
    if not isinstance(registry, ProviderRegistry):
        raise TypeError("registry must be a ProviderRegistry with declared model capabilities")
    app.state.generation_provider_registry = registry
    execution_service = getattr(app.state, "execution_service", None)
    if execution_service is not None:
        execution_service.providers = registry

def configure_scene_services(app: FastAPI, *, repository, media_store=None) -> None:
    """Install the tenant/project-scoped scene registry and optional shared media adapter."""
    app.state.scene_repository = repository
    if media_store is not None:
        app.state.scene_media_store = media_store
        resolver = getattr(app.state, "provider_media_resolver", None)
        if resolver is not None and getattr(resolver, "media_store", media_store) is not media_store:
            raise ValueError("scene references and provider media must share the same content-addressed media store")
    resolver = getattr(app.state, "provider_media_resolver", None)
    if resolver is not None:
        resolver.scene_repository = repository
    execution_service = getattr(app.state, "execution_service", None)
    if execution_service is not None:
        execution_service.scene_repository = repository


def create_app() -> FastAPI:
    app = FastAPI(title="CineStage Director Core API", version="0.3.0")
    app.state.celstudio_projects = {}
    app.state.celstudio_series = {}
    app.state.celstudio_adapter = None
    app.state.asset_bible_repository = None
    app.state.scene_repository = None
    app.state.scene_media_store = None
    app.state.celstudio_asset_manifest_repository = None
    app.state.asset_media_service = None
    app.state.provider_media_resolver = None
    app.state.execution_authenticator = None
    app.state.generation_provider_registry = ProviderRegistry()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "cinestage-director-core"}

    @app.post("/api/v1/director/compile", response_model=DirectorExecutionPlan)
    def compile_endpoint(payload: CompileDirectorRequest) -> DirectorExecutionPlan:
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
    app.include_router(celstudio_router)
    app.include_router(celstudio_series_router)
    app.include_router(assets_router)
    app.include_router(scenes_router)
    return app


app = create_app()


def run() -> None:
    """Run the local development API server."""
    import uvicorn
    uvicorn.run("cinestage.director.api:app", host="127.0.0.1", port=8000, reload=False)
