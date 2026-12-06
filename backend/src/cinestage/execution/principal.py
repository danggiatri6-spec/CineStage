"""Trusted execution identity contract and fail-closed authentication boundary."""
from __future__ import annotations

from typing import Protocol, runtime_checkable
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ExecutionPrincipal(BaseModel):
    """Identity established by a trusted authentication adapter, never request JSON."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    user_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    roles: frozenset[str] = frozenset()
    scopes: frozenset[str] = frozenset()

    @field_validator("user_id", "tenant_id", "project_id")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("identity fields must not be blank")
        return value


@runtime_checkable
class ExecutionAuthenticator(Protocol):
    """Adapter contract for OIDC/JWT or an organization's trusted identity gateway."""
    def authenticate(self, request: Request) -> ExecutionPrincipal | None: ...


def require_execution_principal(request: Request) -> ExecutionPrincipal:
    """Resolve identity only from a server-installed adapter; deny by default."""
    authenticator = getattr(request.app.state, "execution_authenticator", None)
    if authenticator is None:
        raise HTTPException(status_code=401, detail="execution authentication is not configured")
    principal = authenticator.authenticate(request)
    if not isinstance(principal, ExecutionPrincipal):
        raise HTTPException(status_code=401, detail="valid execution identity is required")
    return principal


def require_execution_scope(principal: ExecutionPrincipal, scope: str) -> None:
    if scope not in principal.scopes:
        raise HTTPException(status_code=403, detail=f"missing required scope: {scope}")
