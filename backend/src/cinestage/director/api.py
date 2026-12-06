"""HTTP boundary for Director Core compilation.

The endpoint compiles and previews a plan only. It never queues generation jobs
or authorizes paid provider calls. Production callers must resolve approval and
revision immutability through the trusted RevisionStore before calling the core.
"""
from __future__ import annotations
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict
from .compiler_models import AssetSnapshot, CompilationRequest, DirectorExecutionPlan, ProviderCapabilities
from .models import DirectorIntent
from .plan_compiler import DirectorPlanCompilationError, compile_director_plan
from .validation import validate_director_intent
from cinestage.execution.http_api import router as execution_router

class CompileDirectorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: DirectorIntent
    asset_snapshot: AssetSnapshot
    provider_capabilities: ProviderCapabilities
    compilation_request: CompilationRequest

def create_app() -> FastAPI:
    app = FastAPI(title="CineStage Director Core API", version="0.1.0")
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
    return app

app = create_app()

def run() -> None:
    """Run the local development API server."""
    import uvicorn
    uvicorn.run("cinestage.director.api:app", host="127.0.0.1", port=8000, reload=False)
