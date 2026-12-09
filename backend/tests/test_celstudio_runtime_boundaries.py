from pathlib import Path

import pytest

from cinestage.celstudio.storage import (
    LocalSeriesWorkspaceProvider, SeriesWorkspaceNotFound, SeriesWorkspaceProvider,
)
from cinestage.celstudio.runtime import require_engine_runtime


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
