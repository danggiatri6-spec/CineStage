"""Local CelStudio project and native frame-rendering routes.

Project directories are resolved by trusted application configuration, never by
paths supplied by HTTP request bodies.
"""
from __future__ import annotations
from typing import Any
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from .director_bridge import CelStudioDirectorMapping, CelStudioProjection, compile_director_to_celstudio_script
from .native import NativeCelStudioUnavailable, NativeCelStudioRenderError

router = APIRouter(prefix="/api/v1/celstudio/projects", tags=["celstudio"])


class DirectorPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    director_plan: dict[str, Any]
    set_name: str
    character_by_actor: dict[str, str]
    projection: dict[str, Any]
    default_scale: float = 1.0
    look_duration: float = 0.18
    expression_duration: float = 0.28


class SaveNativeProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    script: dict[str, Any]
    expected_revision: int | None = None


def _adapter(request: Request):
    adapter = getattr(request.app.state, "celstudio_adapter", None)
    projects = getattr(request.app.state, "celstudio_projects", None)
    if adapter is None or not isinstance(projects, dict):
        raise HTTPException(status_code=503, detail="CelStudio native runtime is not configured")
    return adapter, projects


def _project(adapter, projects, project_id: str):
    root = projects.get(project_id)
    if root is None:
        raise HTTPException(status_code=404, detail="CelStudio project not found")
    return root


def _serialize(result):
    data = {"root": str(result.root), "script": result.script}
    film, film_path = getattr(result, "film", None), getattr(result, "film_path", None)
    if film is not None:
        data["film"] = film
    if film_path is not None:
        data["film_path"] = str(film_path)
    return data


def _translate(exc: Exception):
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (NativeCelStudioUnavailable,)):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, (TypeError, ValueError)):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, NativeCelStudioRenderError):
        return HTTPException(status_code=500, detail=str(exc))
    raise exc


@router.get("/{project_id}")
def load_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.load(_project(adapter, projects, project_id)))
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/{project_id}/raw")
def load_raw_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.load_raw(_project(adapter, projects, project_id)))
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/validate")
def validate_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        errors = adapter.validate(_project(adapter, projects, project_id))
        return {"valid": not errors, "errors": errors}
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/compile")
def compile_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.compile(_project(adapter, projects, project_id)))
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/{project_id}/shots/{shot_id}/frame")
def render_frame(project_id: str, shot_id: str, request: Request,
                 t: float = 0.0, width: int | None = None):
    """Return one PNG frame rendered by CelStudio's native Stage/Puppet compositor."""
    adapter, projects = _adapter(request)
    renderer = getattr(adapter, "render_frame", None)
    if not callable(renderer):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no frame renderer")
    try:
        png = renderer(_project(adapter, projects, project_id), shot_id, t, width)
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/director-preview")
def preview_director_plan(project_id: str, payload: DirectorPreviewRequest, request: Request):
    """Compile a DirectorPlan into an unsaved native CelStudio screenplay preview."""
    adapter, projects = _adapter(request)
    try:
        root = _project(adapter, projects, project_id)
        base = adapter.load(root).script
        mapping = CelStudioDirectorMapping(
            set_name=payload.set_name,
            character_by_actor=payload.character_by_actor,
            projection=CelStudioProjection(**payload.projection),
            default_scale=payload.default_scale,
            look_duration=payload.look_duration,
            expression_duration=payload.expression_duration,
        )
        result = compile_director_to_celstudio_script(
            payload.director_plan, base, mapping, native_adapter=adapter, project_root=root
        )
        native_diagnostics = adapter.validate(root, result.script)
        return {"script": result.script, "findings": list(result.findings),
                "native_validation": native_diagnostics, "native_valid": not native_diagnostics, "saved": False}
    except Exception as exc:
        raise _translate(exc) from exc


@router.put("/{project_id}")
def save_project(project_id: str, payload: SaveNativeProjectRequest, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.save(
            _project(adapter, projects, project_id), payload.script,
            expected_revision=payload.expected_revision
        ))
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc
