import subprocess

import pytest

from cinestage.execution.video_keyframes import FFmpegKeyframeExtractor


MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 24
JPEG = b"\xff\xd8\xffframe\xff\xd9"


def test_ffmpeg_extractor_returns_a_complete_bounded_jpeg(monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["input"] = kwargs["input"]
        return subprocess.CompletedProcess(command, 0, stdout=JPEG, stderr=b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    extractor = FFmpegKeyframeExtractor(max_input_bytes=1024, max_output_bytes=1024)
    assert extractor.extract_jpeg(MP4, timestamp_seconds=1.25) == JPEG
    assert captured["input"] == MP4
    assert "pipe:0" in captured["command"]
    assert "pipe:1" in captured["command"]
    assert "-ss" in captured["command"]
    assert "1.25" in captured["command"]
    assert "-fs" in captured["command"]
    assert str(extractor.max_output_bytes) in captured["command"]


def test_ffmpeg_extractor_rejects_invalid_or_oversized_inputs():
    extractor = FFmpegKeyframeExtractor(max_input_bytes=8)
    with pytest.raises(ValueError, match="MP4"):
        extractor.extract_jpeg(b"bad", timestamp_seconds=0)
    with pytest.raises(ValueError, match="limit"):
        extractor.extract_jpeg(MP4, timestamp_seconds=0)


def test_ffmpeg_extractor_rejects_invalid_output(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, stdout=b"not-jpeg", stderr=b""))
    with pytest.raises(ValueError, match="complete JPEG"):
        FFmpegKeyframeExtractor().extract_jpeg(MP4, timestamp_seconds=0)


def test_ffmpeg_extractor_reports_timeout(monkeypatch):
    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 1)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        FFmpegKeyframeExtractor().extract_jpeg(MP4, timestamp_seconds=0)



@pytest.mark.parametrize("timestamp", [float("nan"), float("inf"), float("-inf"), -0.1, True])
def test_ffmpeg_extractor_rejects_non_finite_or_invalid_timestamps(timestamp):
    with pytest.raises(ValueError, match="finite non-negative"):
        FFmpegKeyframeExtractor().extract_jpeg(MP4, timestamp_seconds=timestamp)
