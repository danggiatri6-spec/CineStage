from __future__ import annotations

from types import SimpleNamespace

from cinestage.celstudio.native import NativeCelStudioAdapter


class FakeProject:
    def __init__(self):
        self.compile_calls = 0

    def load(self, path):
        return {}

    def load_raw(self, path):
        return {"revision": 0}

    def check(self, script, path):
        return []

    def compile_project(self, path):
        self.compile_calls += 1
        return ({"fps": 3, "shots": [{"id": "shot-1", "duration": 1.1}]}, path / "film.json")

    def save(self, path, script, expect_revision):
        return script


class FakeFrame:
    def __init__(self, value):
        self.value = value

    def encodeToData(self):
        return self.value


class FakeStage:
    instances = []

    def __init__(self, film, path, width=None):
        self.calls = []
        self.__class__.instances.append(self)

    def frame(self, shot, time_seconds, frame_index):
        self.calls.append((time_seconds, frame_index))
        return FakeFrame(f"png-{frame_index}".encode())


def test_iter_shot_frames_compiles_once_and_emits_half_open_frame_range(tmp_path):
    (tmp_path / "script.json").write_text("{}", encoding="utf-8")
    project = FakeProject()
    FakeStage.instances.clear()
    adapter = NativeCelStudioAdapter(project, SimpleNamespace(Stage=FakeStage))

    frames = list(adapter.iter_shot_frames(tmp_path, "shot-1"))

    assert frames == [(0, b"png-0"), (1, b"png-1"), (2, b"png-2"), (3, b"png-3")]
    assert project.compile_calls == 1
    assert FakeStage.instances[0].calls == [
        (0.0, 0), (1 / 3, 1), (2 / 3, 2), (1.0, 3)
    ]


def test_iter_shot_frames_rejects_invalid_fps_and_missing_shot(tmp_path):
    (tmp_path / "script.json").write_text("{}", encoding="utf-8")
    project = FakeProject()
    adapter = NativeCelStudioAdapter(project, SimpleNamespace(Stage=FakeStage))

    project.compile_project = lambda path: (
        {"fps": 0, "shots": [{"id": "shot-1", "duration": 1}]}, path / "film.json"
    )
    import pytest
    with pytest.raises(Exception, match="invalid FPS"):
        list(adapter.iter_shot_frames(tmp_path, "shot-1"))

    project.compile_project = lambda path: (
        {"fps": 24, "shots": []}, path / "film.json"
    )
    with pytest.raises(KeyError):
        list(adapter.iter_shot_frames(tmp_path, "missing"))
