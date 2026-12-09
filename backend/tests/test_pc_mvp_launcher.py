from pathlib import Path
import runpy


LAUNCHER = Path(__file__).resolve().parents[2] / "scripts" / "run_pc_mvp.py"
ensure_series_root = runpy.run_path(str(LAUNCHER))["ensure_series_root"]


class FakeCelStudioProject:
    @staticmethod
    def create_series(workspace_root, series_id, title):
        root = Path(workspace_root) / series_id
        root.mkdir(parents=True)
        (root / "series.json").write_text(
            '{"id": "%s", "title": "%s"}' % (series_id, title),
            encoding="utf-8",
        )
        return root


def test_launcher_validates_existing_series(tmp_path):
    root = tmp_path / "series-a"
    root.mkdir()
    (root / "series.json").write_text("{}", encoding="utf-8")
    assert ensure_series_root(root, "series-a", "", create=False) == root.resolve()


def test_launcher_creates_series_through_native_celstudio(tmp_path):
    root = tmp_path / "series-a"
    created = ensure_series_root(
        root, "series-a", "Series A",
        create=True, project_module=FakeCelStudioProject,
    )
    assert created == root.resolve()
    assert (created / "series.json").is_file()


def test_launcher_refuses_to_overwrite_existing_series(tmp_path):
    root = tmp_path / "series-a"
    root.mkdir()
    (root / "series.json").write_text("{}", encoding="utf-8")
    try:
        ensure_series_root(
            root, "series-a", "Series A",
            create=True, project_module=FakeCelStudioProject,
        )
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing Series path must never be overwritten")


def test_launcher_requires_series_folder_to_match_logical_id(tmp_path):
    try:
        ensure_series_root(
            tmp_path / "other-name", "series-a", "Series A",
            create=True, project_module=FakeCelStudioProject,
        )
    except ValueError as exc:
        assert "folder name" in str(exc)
    else:
        raise AssertionError("Series path mismatch must be rejected")
