"""HTTP boundary for Director Core, CelStudio, and project assets."""
from __future__ import annotations
from pathlib import Path
from typing import Mapping
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from .compiler_models import AssetSnapshot, CompilationRequest, DirectorExecutionPlan, ProviderCapabilities
from .models import DirectorIntent
from .screenplay_planner import ScreenplayPlanningError, plan_screenplay
from .screenplay_text import ScreenplayTextError, parse_screenplay_text
from .scene_coverage import SceneCoverageError, build_scene_coverage
from .plan_compiler import DirectorPlanCompilationError, compile_director_plan
from .validation import validate_director_intent
from cinestage.execution.http_api import router as execution_router
from cinestage.celstudio.http_api import router as celstudio_router, series_router as celstudio_series_router
from cinestage.assets.http_api import router as assets_router
from cinestage.assets.media import AssetMediaStore
from cinestage.assets.repository import AssetBibleRepository
from cinestage.celstudio.manifest_repository import CelStudioAssetManifestRepository
from cinestage.execution.providers import ProviderRegistry


class PlanScreenplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screenplay: dict
    fps: float = 24.0
    words_per_second: float = 2.7
    pause_seconds: float = 0.45


class PlanScreenplayCoverageRequest(PlanScreenplayRequest):
    coverage_selection: dict[str, list[str]] | None = None


class ParseScreenplayTextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    screenplay_id: str = "screenplay"
    actor_id_by_name: dict[str, str]
    set_id_by_scene: dict[str, str] | None = None
    fps: float = 24.0
    words_per_second: float = 2.7
    pause_seconds: float = 0.45


class PlanScreenplayTextCoverageRequest(ParseScreenplayTextRequest):
    coverage_selection: dict[str, list[str]] | None = None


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
    execution_service = getattr(app.state, "execution_service", None)
    if execution_service is not None:
        execution_service.media_resolver = app.state.provider_media_resolver
        execution_service.asset_bible_repository = repository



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
    app.state.execution_authenticator = None
    app.state.generation_provider_registry = ProviderRegistry()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "cinestage-director-core"}

    @app.post("/api/v1/director/parse-screenplay-text")
    def parse_screenplay_text_endpoint(payload: ParseScreenplayTextRequest) -> dict:
        """Parse conservative screenplay text and return reviewable DirectorPlans."""
        try:
            screenplay = parse_screenplay_text(
                payload.text,
                screenplay_id=payload.screenplay_id,
                actor_id_by_name=payload.actor_id_by_name,
                set_id_by_scene=payload.set_id_by_scene,
            )
            return plan_screenplay(
                screenplay, fps=payload.fps,
                words_per_second=payload.words_per_second, pause_seconds=payload.pause_seconds,
            )
        except (ScreenplayTextError, ScreenplayPlanningError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/v1/director/plan-screenplay-text-coverage")
    def plan_screenplay_text_coverage_endpoint(payload: PlanScreenplayTextCoverageRequest) -> dict:
        """Parse screenplay text, plan beats, then expand into a canonical shot sequence."""
        try:
            screenplay = parse_screenplay_text(
                payload.text,
                screenplay_id=payload.screenplay_id,
                actor_id_by_name=payload.actor_id_by_name,
                set_id_by_scene=payload.set_id_by_scene,
            )
            planned = plan_screenplay(
                screenplay, fps=payload.fps,
                words_per_second=payload.words_per_second, pause_seconds=payload.pause_seconds,
            )
            return build_scene_coverage(planned, selections=payload.coverage_selection)
        except (ScreenplayTextError, ScreenplayPlanningError, SceneCoverageError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/v1/director/plan-screenplay")
    def plan_screenplay_endpoint(payload: PlanScreenplayRequest) -> dict:
        try:
            return plan_screenplay(payload.screenplay, fps=payload.fps,
                words_per_second=payload.words_per_second, pause_seconds=payload.pause_seconds)
        except ScreenplayPlanningError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/v1/director/plan-screenplay-coverage")
    def plan_screenplay_coverage_endpoint(payload: PlanScreenplayCoverageRequest) -> dict:
        try:
            planned = plan_screenplay(
                payload.screenplay, fps=payload.fps,
                words_per_second=payload.words_per_second, pause_seconds=payload.pause_seconds,
            )
            return build_scene_coverage(planned, selections=payload.coverage_selection)
        except (ScreenplayPlanningError, SceneCoverageError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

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
    return app


app = create_app()


def run() -> None:
    """Run the local development API server."""
    import uvicorn
    uvicorn.run("cinestage.director.api:app", host="127.0.0.1", port=8000, reload=False)
