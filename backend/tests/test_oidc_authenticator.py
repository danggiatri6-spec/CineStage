"""Tests for the fail-closed OIDC execution authenticator."""
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

from cinestage.execution.oidc import OIDCConfig, OIDCJWTAuthenticator


class Headers:
    def __init__(self, authorization=None):
        self._headers = {} if authorization is None else {"authorization": authorization}
    def get(self, name, default=""):
        return self._headers.get(name.lower(), default)


class FakeRequest:
    def __init__(self, authorization=None):
        self.headers = Headers(authorization)


def config(**kwargs):
    return OIDCConfig(issuer="https://issuer.example/",
        audience="cinestage-api", jwks_url="https://issuer.example/.well-known/jwks.json",
        **kwargs)


def test_oidc_config_rejects_symmetric_algorithms_and_http_jwks():
    with pytest.raises(ValueError):
        config(algorithms=("HS256",))
    with pytest.raises(ValueError):
        OIDCConfig(issuer="issuer", audience="api", jwks_url="http://issuer/jwks")


def test_oidc_authenticator_validates_claims_and_maps_principal(monkeypatch):
    import jwt
    import cinestage.execution.oidc as oidc_module

    class FakeJWKS:
        def __init__(self, *args, **kwargs):
            pass
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key="verified-public-key")

    captured = {}
    def decode(token, key, **kwargs):
        captured.update(token=token, key=key, **kwargs)
        return {"sub": "user-1", "tenant_id": "tenant-1", "project_id": "project-1",
            "scope": "execution:read execution:create", "roles": ["director"],
            "iss": "https://issuer.example/", "aud": "cinestage-api",
            "exp": 2000000000, "iat": 1900000000}

    monkeypatch.setattr(oidc_module, "OIDCConfig", OIDCConfig)
    monkeypatch.setattr(jwt, "decode", decode)
    monkeypatch.setattr(oidc_module, "PyJWKClient", FakeJWKS, raising=False)
    # Patch the symbol imported by the adapter constructor.
    monkeypatch.setattr(jwt, "PyJWKClient", FakeJWKS, raising=False)
    auth = OIDCJWTAuthenticator(config())
    principal = auth.authenticate(FakeRequest("Bearer signed.jwt"))
    assert principal.user_id == "user-1"
    assert principal.tenant_id == "tenant-1"
    assert principal.project_id == "project-1"
    assert principal.scopes == frozenset({"execution:read", "execution:create"})
    assert principal.roles == frozenset({"director"})
    assert captured["algorithms"] == ["RS256"]
    assert captured["issuer"] == "https://issuer.example/"
    assert captured["audience"] == "cinestage-api"


def test_oidc_authenticator_rejects_missing_bearer_and_unscoped_claims(monkeypatch):
    import jwt
    from cinestage.execution import oidc as oidc_module

    class FakeJWKS:
        def __init__(self, *args, **kwargs):
            pass
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key="key")

    monkeypatch.setattr(jwt, "decode", lambda *args, **kwargs: {
        "sub": "user-1", "exp": 2000000000, "iat": 1900000000,
        "iss": "https://issuer.example/", "aud": "cinestage-api"})
    monkeypatch.setattr(jwt, "PyJWKClient", FakeJWKS, raising=False)
    auth = OIDCJWTAuthenticator(config())
    assert auth.authenticate(FakeRequest()) is None
    assert auth.authenticate(FakeRequest("Basic abc")) is None
    assert auth.authenticate(FakeRequest("Bearer token")) is None


def test_oidc_invalid_signature_is_rejected(monkeypatch):
    import jwt
    from cinestage.execution.oidc import OIDCJWTAuthenticator

    class FakeJWKS:
        def __init__(self, *args, **kwargs):
            pass
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key="key")

    def reject(*args, **kwargs):
        raise jwt.InvalidTokenError("bad signature")

    monkeypatch.setattr(jwt, "decode", reject)
    monkeypatch.setattr(jwt, "PyJWKClient", FakeJWKS, raising=False)
    assert OIDCJWTAuthenticator(config()).authenticate(
        FakeRequest("Bearer tampered")) is None
