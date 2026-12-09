from pathlib import Path
from types import SimpleNamespace

import pytest

from cinestage.celstudio import render_export


class FakeFrame:
    def encodeToData(self):
        return b"png-frame"


class FakeStage:
    def __init__(self, film, root, width=None):
        self.film = film
        self.root = root
        self.width = width

    def frame(self, shot, t, frame_index=0):
        assert frame_index >= 0
        self.frame_indices = getattr(self, "frame_indices", [])
        self.frame_indices.append((shot["id"], frame_index))
        return FakeFrame()


class FakeProcess:
    def __init__(self, command, **kwargs):
        self.command = command
        self.stdin = self
        self.stderr_file = kwargs.get("stderr")
        self.closed = False
        self.returncode = None

    def write(self, data):
        assert data == b"png-frame"

    def close(self):
        self.closed = True

    def poll(self):
        return self.returncode

    def wait(self):
        assert self.closed
        if self.stderr_file is not None:
            self.stderr_file.write(b"")
        Path(self.command[-1]).write_bytes(b"mp4")
        self.returncode = 0
        return 0

    def kill(self):
        self.returncode = -9


class FakeAdapter:
    def __init__(self, root):
        self.root = root
        self.stage_instances = []
        def make_stage(*args, **kwargs):
            instance = FakeStage(*args, **kwargs)
            self.stage_instances.append(instance)
            return instance
        self._stage = SimpleNamespace(Stage=make_stage)

    def _episode_root(self, series_root, episode_id):
        return self.root

    def compile_episode_timeline(self, series_root, episode_id):
        return {
            "film": {
                "fps": 24,
                "shots": [
                    {"id": "shot-1", "duration": 1.0},
                    {"id": "shot-2", "duration": 0.5},
                ],
            }
        }


def test_native_export_writes_complete_mp4_without_ai(monkeypatch, tmp_path):
    episode = tmp_path / "episodes" / "ep01"
    episode.mkdir(parents=True)
    monkeypatch.setattr(render_export.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(render_export.subprocess, "Popen", FakeProcess)

    result = render_export.render_episode_video(
        FakeAdapter(episode), tmp_path, "ep01", include_audio=True
    )

    output = Path(result["file"])
    assert output.is_file()
    assert output.read_bytes() == b"mp4"
    assert result["frames"] == 36
    assert result["fps"] == 24
    assert result["duration"] == 1.5
    assert result["audio_included"] is False
    assert result["filename"].endswith(".mp4")


def test_native_export_rejects_invalid_width_before_render(monkeypatch, tmp_path):
    episode = tmp_path / "episodes" / "ep01"
    episode.mkdir(parents=True)
    monkeypatch.setattr(render_export.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    with pytest.raises(ValueError, match="width"):
        render_export.render_episode_video(
            FakeAdapter(episode), tmp_path, "ep01", width=20
        )


def test_native_export_rejects_empty_film(monkeypatch, tmp_path):
    episode = tmp_path / "episodes" / "ep01"
    episode.mkdir(parents=True)
    adapter = FakeAdapter(episode)
    adapter.compile_episode_timeline = lambda *_: {"film": {"fps": 24, "shots": []}}
    monkeypatch.setattr(render_export.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    with pytest.raises(render_export.NativeEpisodeExportError, match="no compiled shots"):
        render_export.render_episode_video(adapter, tmp_path, "ep01")


def test_native_export_resets_frame_index_for_each_shot(monkeypatch, tmp_path):
    episode = tmp_path / "episodes" / "ep01"
    episode.mkdir(parents=True)
    adapter = FakeAdapter(episode)
    monkeypatch.setattr(render_export.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(render_export.subprocess, "Popen", FakeProcess)

    render_export.render_episode_video(adapter, tmp_path, "ep01", include_audio=False)

    assert adapter.stage_instances[0].root == tmp_path
    frames = adapter.stage_instances[0].frame_indices
    assert frames[:2] == [("shot-1", 0), ("shot-1", 1)]
    assert frames[24:26] == [("shot-2", 0), ("shot-2", 1)]



def test_native_export_reports_ffmpeg_failure_without_pipe_deadlock(monkeypatch, tmp_path):
    episode = tmp_path / "episodes" / "ep01"
    episode.mkdir(parents=True)
    monkeypatch.setattr(render_export.shutil, "which", lambda name: "/usr/bin/ffmpeg")

    class FailedProcess(FakeProcess):
        def wait(self):
            assert self.closed
            self.stderr_file.write(b"encoder failed")
            self.returncode = 1
            return 1

    monkeypatch.setattr(render_export.subprocess, "Popen", FailedProcess)
    with pytest.raises(render_export.NativeEpisodeExportError, match="encoder failed"):
        render_export.render_episode_video(
            FakeAdapter(episode), tmp_path, "ep01", include_audio=False
        )
    assert not list((episode / "renders").glob("*.mp4"))



def test_native_export_handles_ffmpeg_closed_stdin_during_cleanup(monkeypatch, tmp_path):
    episode = tmp_path / "episodes" / "ep01"
    episode.mkdir(parents=True)
    monkeypatch.setattr(render_export.shutil, "which", lambda name: "/usr/bin/ffmpeg")

    class BrokenPipeProcess(FakeProcess):
        def write(self, data):
            self.returncode = 1
            raise BrokenPipeError("FFmpeg closed stdin")

        def close(self):
            self.closed = True
            raise BrokenPipeError("stdin already closed")

    monkeypatch.setattr(render_export.subprocess, "Popen", BrokenPipeProcess)
    with pytest.raises(render_export.NativeEpisodeExportError, match="FFmpeg closed stdin"):
        render_export.render_episode_video(
            FakeAdapter(episode), tmp_path, "ep01", include_audio=False
        )
    assert not list((episode / "renders").glob("*.mp4"))
