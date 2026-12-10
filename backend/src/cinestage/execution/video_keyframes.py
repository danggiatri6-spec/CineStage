"""Bounded FFmpeg keyframe extraction for generated MP4 review workflows."""
from __future__ import annotations

import math
import subprocess
from typing import Protocol


class KeyframeExtractor(Protocol):
    def extract_jpeg(self, video_bytes: bytes, *, timestamp_seconds: float) -> bytes: ...


class FFmpegKeyframeExtractor:
    """Extract one JPEG frame from MP4 bytes without shell interpolation or temp paths."""

    def __init__(self, *, ffmpeg_path: str = "ffmpeg", timeout_seconds: float = 30,
                 max_input_bytes: int = 512 * 1024 * 1024,
                 max_output_bytes: int = 20 * 1024 * 1024):
        if not ffmpeg_path or timeout_seconds <= 0 or max_input_bytes < 1 or max_output_bytes < 1:
            raise ValueError("invalid FFmpeg extractor configuration")
        self.ffmpeg_path = ffmpeg_path
        self.timeout_seconds = timeout_seconds
        self.max_input_bytes = max_input_bytes
        self.max_output_bytes = max_output_bytes

    def extract_jpeg(self, video_bytes: bytes, *, timestamp_seconds: float) -> bytes:
        if not isinstance(video_bytes, bytes) or not video_bytes or len(video_bytes) > self.max_input_bytes:
            raise ValueError("video input is empty or exceeds the configured limit")
        if (isinstance(timestamp_seconds, bool)
                or not isinstance(timestamp_seconds, (int, float))
                or not math.isfinite(timestamp_seconds) or timestamp_seconds < 0):
            raise ValueError("timestamp_seconds must be a finite non-negative number")
        if len(video_bytes) < 12 or video_bytes[4:8] != b"ftyp":
            raise ValueError("keyframe source is not an ISO-BMFF/MP4 payload")
        command = [
            self.ffmpeg_path, "-nostdin", "-v", "error", "-i", "pipe:0",
            "-ss", str(float(timestamp_seconds)), "-frames:v", "1",
            "-an", "-sn", "-dn", "-f", "image2pipe", "-vcodec", "mjpeg",
            "-fs", str(self.max_output_bytes), "pipe:1",
        ]
        try:
            result = subprocess.run(
                command, input=video_bytes, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, timeout=self.timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("keyframe extraction timed out") from exc
        except OSError as exc:
            raise RuntimeError("FFmpeg is unavailable or could not be started") from exc
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"keyframe extraction failed: {detail}")
        frame = result.stdout
        if not frame or len(frame) > self.max_output_bytes:
            raise ValueError("extracted keyframe is empty or exceeds the configured limit")
        if not (frame.startswith(b"\\xff\\xd8\\xff") and frame.endswith(b"\\xff\\xd9")):
            raise ValueError("FFmpeg output is not a complete JPEG image")
        return frame
