"""Opt-in loopback-only bearer authentication for the single-user desktop MVP."""
from __future__ import annotations

import hmac
import ipaddress

from fastapi import Request

from .principal import ExecutionPrincipal


class LocalDesktopBearerAuthenticator:
    """Authenticate one local user without weakening the default deny boundary.

    The API must remain bound to loopback. Tokens are supplied out-of-band via
    environment configuration and are never accepted from request JSON.
    """

    def __init__(self, *, token: str, project_id: str):
        if not isinstance(token, str) or len(token) < 32:
            raise ValueError("Local desktop access tokens must contain at least 32 characters")
        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("Local desktop project ID is required")
        self._token = token.encode("utf-8")
        self._project_id = project_id
        self._principal = ExecutionPrincipal(
            user_id="local-user",
            tenant_id="local-desktop",
            project_id=project_id,
            roles={"director"},
            scopes={"scripts:read", "scripts:write", "assets:read", "assets:write", "assets:review"},
        )

    def authenticate(self, request: Request) -> ExecutionPrincipal | None:
        client = getattr(request, "client", None)
        host = getattr(client, "host", None)
        try:
            address = ipaddress.ip_address(str(host).split("%", 1)[0])
        except ValueError:
            return None
        if not address.is_loopback:
            return None

        headers = getattr(request, "headers", {})
        authorization = headers.get("authorization", "")
        scheme, _, supplied = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied:
            return None
        if not hmac.compare_digest(self._token, supplied.encode("utf-8")):
            return None
        return self._principal
