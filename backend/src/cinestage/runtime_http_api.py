"""Authenticated runtime discovery endpoints for desktop and cloud clients."""
from __future__ import annotations

from dataclasses import asdict
from fastapi import APIRouter, Depends, HTTPException, Request

from cinestage.execution.principal import (
    ExecutionPrincipal,
    require_execution_principal,
    require_execution_scope,
)

router = APIRouter(prefix="/api/v1/runtime", tags=["runtime"])


def _adapter(request):
    adapter = getattr(request.app.state, "runtime_adapter", None)
    if adapter is None:
        raise HTTPException(status_code=503, detail="Runtime adapter is not configured")
    return adapter


@router.get("")
def describe_runtime(
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Return only the selected runtime's explicit capabilities; never local paths."""
    require_execution_scope(principal, "scripts:read")
    adapter = _adapter(request)
    try:
        descriptor = adapter.describe()
        return asdict(descriptor)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Runtime descriptor is unavailable") from exc


@router.get("/health")
def runtime_health(
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Return authenticated runtime health without exposing filesystem details."""
    require_execution_scope(principal, "scripts:read")
    adapter = _adapter(request)
    try:
        health = adapter.health()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Runtime health probe failed") from exc
    if not health.healthy:
        raise HTTPException(status_code=503, detail=health.message or "Runtime is unhealthy")
    return asdict(health)
