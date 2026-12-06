"""Local CelStudio project routes.

Project directories are resolved by trusted application configuration, never by
paths supplied in HTTP request bodies. This prevents the API from becoming an
arbitrary filesystem reader/writer.
"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .native import NativeCelStudioUnavailable

router = APIRouter(prefix="/api/v1/celstudio/projects", tags=["celstudio"])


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
    try:
        return root
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Invalid project registry entry") from exc


def _serialize(result):
    data = {
        "root": str(result.root),
        "script": result.script,
    }
    film = getattr(result, "film", None)
    film_path = getattr(result, "film_path", None)
    if film is not None:
        data["film"] = film
    if film_path is not None:
        data["film_path"] = str(film_path)
    return data


def _translate(exc: Exception):
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, NativeCelStudioUnavailable):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, (TypeError, ValueError)):
        return HTTPException(status_code=422, detail=str(exc))
    raise exc


@router.get("/{project_id}")
def load_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    root = _project(adapter, projects, project_id)
    try:
        return _serialize(adapter.load(root))
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/{project_id}/raw")
def load_raw_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    root = _project(adapter, projects, project_id)
    try:
        return _serialize(adapter.load_raw(root))
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/validate")
def validate_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    root = _project(adapter, projects, project_id)
    try:
        return {"valid": not (errors := adapter.validate(root)), "errors": errors}
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/compile")
def compile_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    root = _project(adapter, projects, project_id)
    try:
        return _serialize(adapter.compile(root))
    except Exception as exc:
        raise _translate(exc) from exc


@router.put("/{project_id}")
def save_project(project_id: str, payload: SaveNativeProjectRequest, request: Request):
    adapter, projects = _adapter(request)
    root = _project(adapter, projects, project_id)
    try:
        return _serialize(adapter.save(
            root, payload.script, expected_revision=payload.expected_revision
        ))
    except Exception as exc:
        # Native ScriptError is deliberately not swallowed as a success; expose a
        # client-safe validation/conflict response without leaking a traceback.
        from .native import NativeCelStudioUnavailable
        if isinstance(exc, NativeCelStudioUnavailable):
            raise _translate(exc) from exc
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc
