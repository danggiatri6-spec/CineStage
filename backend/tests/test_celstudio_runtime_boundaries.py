from pathlib import Path

import pytest

from cinestage.celstudio.storage import (
    LocalSeriesWorkspaceProvider, TenantScopedSeriesWorkspaceProvider,
    SeriesWorkspaceNotFound, SeriesWorkspaceProvider,
)
from cinestage.celstudio.runtime import require_engine_runtime
from cinestage.execution.principal import ExecutionPrincipal


def make_series(root: Path):
    root.mkdir(parents=True)
    (root / "series.json").write_text('{"kind":"series","id":"demo"}', encoding="utf-8")
    return root


def test_local_workspace_provider_resolves_only_registered_series(tmp_path):
    root = make_series(tmp_path / "series-a")
    provider = LocalSeriesWorkspaceProvider({"series-a": root})
    assert isinstance(provider, SeriesWorkspaceProvider)
    assert provider.resolve_series("series-a") == root.resolve()
    with pytest.raises(SeriesWorkspaceNotFound):
        provider.resolve_series("not-registered")


def test_local_workspace_provider_rejects_invalid_roots_and_ids(tmp_path):
    with pytest.raises(ValueError, match="Series IDs"):
        LocalSeriesWorkspaceProvider({"../escape": tmp_path})
    with pytest.raises(ValueError, match="CelStudio Series directory"):
        LocalSeriesWorkspaceProvider({"broken": tmp_path})


def test_workspace_provider_detects_workspace_removed_after_startup(tmp_path):
    root = make_series(tmp_path / "series-a")
    provider = LocalSeriesWorkspaceProvider({"series-a": root})
    (root / "series.json").unlink()
    with pytest.raises(SeriesWorkspaceNotFound):
        provider.resolve_series("series-a")


def test_engine_runtime_contract_fails_fast_for_incomplete_runtime():
    class Incomplete:
        def load_series(self, root):
            return {}

    with pytest.raises(TypeError, match="save_series"):
        require_engine_runtime(Incomplete())


def test_engine_runtime_contract_accepts_native_adapter_shape():
    class Runtime:
        def load_series(self, root): return {}
        def save_series(self, root, series, *, expected_revision): return {}
        def compile_episode_timeline(self, root, episode_id): return {}
        def patch_episode_timeline(self, root, episode_id, operations, *, expected_revision): return {}
        def render_episode_frame(self, root, episode_id, shot_id, time_seconds, width=None): return b""
        def action_catalogue(self): return {}

    assert require_engine_runtime(Runtime()) is not None



def test_tenant_scoped_provider_resolves_only_authenticated_tenant_and_project(tmp_path):
    tenant_a = make_series(tmp_path / "tenant-a" / "project-1")
    tenant_b = make_series(tmp_path / "tenant-b" / "project-1")
    provider = TenantScopedSeriesWorkspaceProvider(tmp_path)
    principal_a = ExecutionPrincipal(
        user_id="user-a", tenant_id="tenant-a", project_id="project-1",
        scopes=frozenset({"scripts:read"}),
    )
    principal_b = ExecutionPrincipal(
        user_id="user-b", tenant_id="tenant-b", project_id="project-1",
        scopes=frozenset({"scripts:read"}),
    )
    assert provider.resolve_principal_series(principal_a) == tenant_a.resolve()
    assert provider.resolve_principal_series(principal_b) == tenant_b.resolve()
    assert provider.resolve_principal_series(principal_a) != provider.resolve_principal_series(principal_b)


def test_tenant_scoped_provider_fails_closed_for_missing_or_unsafe_scope(tmp_path):
    provider = TenantScopedSeriesWorkspaceProvider(tmp_path)
    missing = ExecutionPrincipal(
        user_id="user", tenant_id="tenant", project_id="missing",
        scopes=frozenset({"scripts:read"}),
    )
    traversal = ExecutionPrincipal(
        user_id="user", tenant_id="../outside", project_id="project",
        scopes=frozenset({"scripts:read"}),
    )
    with pytest.raises(SeriesWorkspaceNotFound):
        provider.resolve_principal_series(missing)
    with pytest.raises(SeriesWorkspaceNotFound):
        provider.resolve_principal_series(traversal)


def test_tenant_scoped_provider_rejects_symlink_escape(tmp_path):
    root = tmp_path / "workspaces"
    root.mkdir()
    outside = make_series(tmp_path / "outside")
    tenant_root = root / "tenant"
    tenant_root.mkdir()
    (tenant_root / "project").symlink_to(outside, target_is_directory=True)
    provider = TenantScopedSeriesWorkspaceProvider(root)
    principal = ExecutionPrincipal(
        user_id="user", tenant_id="tenant", project_id="project",
        scopes=frozenset({"scripts:read"}),
    )
    with pytest.raises(SeriesWorkspaceNotFound):
        provider.resolve_principal_series(principal)


def test_tenant_scoped_provider_requires_principal_for_resolution(tmp_path):
    provider = TenantScopedSeriesWorkspaceProvider(tmp_path)
    with pytest.raises(SeriesWorkspaceNotFound, match="Tenant identity"):
        provider.resolve_series("project")
