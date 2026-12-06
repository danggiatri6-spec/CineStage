from types import SimpleNamespace
import pytest
from fastapi import HTTPException

from cinestage.execution.principal import (
    ExecutionPrincipal, require_execution_principal, require_execution_scope,
)


def test_execution_principal_requires_nonblank_tenant_project_and_user():
    with pytest.raises(ValueError):
        ExecutionPrincipal(user_id="u", tenant_id=" ", project_id="p")
    with pytest.raises(ValueError):
        ExecutionPrincipal(user_id="u", tenant_id="t", project_id="")


def test_execution_principal_is_immutable_and_has_explicit_scopes():
    principal = ExecutionPrincipal(user_id="u1", tenant_id="t1", project_id="p1",
                                   roles={"director"}, scopes={"jobs:read"})
    with pytest.raises(Exception):
        principal.user_id = "attacker"
    require_execution_scope(principal, "jobs:read")
    with pytest.raises(HTTPException) as exc:
        require_execution_scope(principal, "jobs:write")
    assert exc.value.status_code == 403


def test_authentication_boundary_fails_closed_without_server_adapter():
    app = SimpleNamespace(state=SimpleNamespace())
    request = SimpleNamespace(app=app)
    with pytest.raises(HTTPException) as exc:
        require_execution_principal(request)
    assert exc.value.status_code == 401


def test_authentication_boundary_accepts_only_adapter_created_principal():
    expected = ExecutionPrincipal(user_id="u", tenant_id="t", project_id="p",
                                  scopes={"jobs:read"})
    app = SimpleNamespace(state=SimpleNamespace(
        execution_authenticator=SimpleNamespace(authenticate=lambda request: expected)))
    assert require_execution_principal(SimpleNamespace(app=app)) is expected

    app.state.execution_authenticator = SimpleNamespace(authenticate=lambda request: {
        "user_id": "attacker", "tenant_id": "t", "project_id": "p"})
    with pytest.raises(HTTPException) as exc:
        require_execution_principal(SimpleNamespace(app=app))
    assert exc.value.status_code == 401
