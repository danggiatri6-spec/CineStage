""""HTTP boundary for Director Core and native CelStudio project operations.

CelStudio project roots are registered by trusted local application code through
configure_celstudio_projects(); they are never accepted from HTTP clients.
"""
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
from cinestage.celstudio.http_api import router as celstudio_router


class CompileDirectorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: DirectorIntent
    asset_snapshot: AssetSnapshot
    provider_capabilities: ProviderCapabilities
    compilation_request: CompilationRequest


def configure_celstudio_projects(app: FastAPI, projects: Mapping[str, str | Path], adapter=None) -> None:
    """Register trusted project IDs and roots for the local CelStudio API.

    Call this from deployment/bootstrap code after authenticating the operator.
    The optional adapter enables fake runtimes in tests; otherwise the native
    CelStudio runtime is imported lazily on first configuration.
    """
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


def create_app() -> FastAPI:
    app = FastAPI(title="CineStage Director Core API", version="0.2.0")
    app.state.celstudio_projects = {}
    app.state.celstudio_adapter = None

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
    return app


app = create_app()


def run() -> None:
    """Run the local development API server."""
    import uvicorn
    uvicorn.run("cinestage.director.api:app", host="127.0.0.1", port=8000, reload=False)
