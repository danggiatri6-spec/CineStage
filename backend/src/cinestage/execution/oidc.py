"""Strict OIDC JWT bearer authentication adapter for execution APIs.

The adapter validates asymmetric signatures through a cached JWKS client and
fails closed. Tenant/project claims must be issued by the configured identity
provider; application membership checks can be layered before returning a principal.
"""
from __future__ import annotations

from typing import Any
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .principal import ExecutionPrincipal


class OIDCConfigurationError(ValueError):
    pass


class OIDCConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    issuer: str = Field(min_length=1)
    audience: str = Field(min_length=1)
    jwks_url: str = Field(min_length=1)
    algorithms: tuple[str, ...] = ("RS256",)
    leeway_seconds: int = Field(default=30, ge=0, le=300)
    tenant_claim: str = "tenant_id"
    project_claim: str = "project_id"
    scopes_claim: str = "scope"
    roles_claim: str = "roles"

    @field_validator("issuer", "audience", "tenant_claim", "project_claim",
                     "scopes_claim", "roles_claim")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("OIDC configuration values must not be blank")
        return value

    @field_validator("jwks_url")
    @classmethod
    def require_https_jwks(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("JWKS URL must use HTTPS")
        return value

    @field_validator("algorithms")
    @classmethod
    def asymmetric_algorithms_only(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        allowed = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512",
                   "PS256", "PS384", "PS512", "EdDSA"}
        if not value or len(set(value)) != len(value) or not set(value) <= allowed:
            raise ValueError("only unique, explicitly allowed asymmetric JWT algorithms are supported")
        return value

    @model_validator(mode="after")
    def distinct_scope_claims(self):
        if self.tenant_claim == self.project_claim:
            raise ValueError("tenant and project claims must be distinct")
        return self


class OIDCJWTAuthenticator:
    """FastAPI authenticator backed by PyJWT's JWKS key resolver."""

    def __init__(self, config: OIDCConfig):
        try:
            import jwt
            from jwt import PyJWKClient
        except ImportError as exc:  # pragma: no cover - depends on installation
            raise OIDCConfigurationError(
                "Install the 'oidc' optional dependency (PyJWT[crypto]) to enable OIDC"
            ) from exc
        self._jwt = jwt
        self.config = config
        self._jwks = PyJWKClient(config.jwks_url, cache_jwk_set=True,
                                 cache_keys=True, lifespan=300)

    @staticmethod
    def _claim_strings(value: Any, *, split: bool = False) -> frozenset[str]:
        if isinstance(value, str):
            values = value.split() if split else [value]
        elif isinstance(value, (list, tuple, set, frozenset)):
            values = value
        else:
            return frozenset()
        return frozenset(item.strip() for item in values
                         if isinstance(item, str) and item.strip())

    def authenticate(self, request: Request) -> ExecutionPrincipal | None:
        header = request.headers.get("authorization", "")
        scheme, separator, token = header.partition(" ")
        if not separator or scheme.lower() != "bearer" or not token.strip():
            return None
        try:
            signing_key = self._jwks.get_signing_key_from_jwt(token.strip()).key
            claims = self._jwt.decode(
                token.strip(), signing_key, algorithms=list(self.config.algorithms),
                issuer=self.config.issuer, audience=self.config.audience,
                leeway=self.config.leeway_seconds,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
            subject = claims.get("sub")
            tenant = claims.get(self.config.tenant_claim)
            project = claims.get(self.config.project_claim)
            if not all(isinstance(v, str) and v.strip()
                       for v in (subject, tenant, project)):
                return None
            scope_value = claims.get(self.config.scopes_claim, claims.get("scp", []))
            return ExecutionPrincipal(
                user_id=subject, tenant_id=tenant, project_id=project,
                scopes=self._claim_strings(scope_value, split=isinstance(scope_value, str)),
                roles=self._claim_strings(claims.get(self.config.roles_claim, [])),
            )
        except self._jwt.InvalidTokenError:
            return None
        except Exception as exc:
            # JWKS/network/configuration failures are authentication failures, never
            # a reason to trust an unverified token or fall back to caller identity.
            if exc.__class__.__module__.startswith("jwt"):
                return None
            raise HTTPException(status_code=503, detail="identity provider key service unavailable") from exc
