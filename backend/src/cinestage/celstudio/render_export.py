"""Deterministic, AI-independent MP4 export for native CelStudio Episodes."""
from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path


class NativeEpisodeExportError(RuntimeError):
    """A native Episode could not be exported to a video file."""


def render_episode_video(adapter, series_root, episode_id: str, *, width: int | None = None,
                         include_audio: bool = True) -> dict:
    """Render the compiled CelStudio film to H.264 MP4 and optionally mux native audio.

    The render path is local and deterministic: CelStudio Stage produces every frame;
    FFmpeg only encodes those frames and muxes the optional project-owned audio mix.
    No AI provider or network service is used.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise NativeEpisodeExportError("FFmpeg is required for native MP4 export")
    timeline = adapter.compile_episode_timeline(series_root, episode_id)
    film = timeline.get("film")
    if not isinstance(film, dict) or not isinstance(film.get("shots"), list) or not film["shots"]:
        raise NativeEpisodeExportError("Episode has no compiled shots to export")
    fps = film.get("fps")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not math.isfinite(fps) or fps <= 0 or fps > 120:
        raise NativeEpisodeExportError("Compiled film has an invalid frame rate")
    if width is not None and (not isinstance(width, int) or isinstance(width, bool) or not 64 <= width <= 3840):
        raise ValueError("width must be an integer between 64 and 3840")

    episode_root = adapter._episode_root(series_root, episode_id)
    stage_module = getattr(adapter, "_stage", None)
    if stage_module is None or not callable(getattr(stage_module, "Stage", None)):
        raise NativeEpisodeExportError("CelStudio Stage renderer is not installed")
    # Episode film assets are rooted at the shared Series library, not
    # inside episodes/<id>. CelStudio's compiler stores character/set/asset
    # paths relative to that shared root.
    asset_root = Path(series_root).expanduser().resolve()
    try:
        stage = stage_module.Stage(film, asset_root, width=width)
    except Exception as exc:
        raise NativeEpisodeExportError(f"Could not initialize CelStudio Stage: {exc}") from exc

    audio_project = None
    if include_audio and (episode_root / "audio.json").is_file():
        try:
            from importlib import import_module
            audio_project = import_module("celstudio.v2.audio_project")
            stored_audio = audio_project.load_project(episode_root)
            audio_fps = stored_audio.timeline.fps_num / stored_audio.timeline.fps_den
            if not math.isfinite(audio_fps) or not math.isclose(audio_fps, fps, rel_tol=0.0, abs_tol=1e-6):
                raise NativeEpisodeExportError(
                    f"Native audio frame rate ({audio_fps}) does not match animation frame rate ({fps})"
                )
        except NativeEpisodeExportError:
            raise
        except Exception as exc:
            raise NativeEpisodeExportError(f"Could not load native Episode audio timeline: {exc}") from exc

    frame_counts = []
    total_frames = 0
    for shot in film["shots"]:
        if not isinstance(shot, dict):
            raise NativeEpisodeExportError("Compiled film contains an invalid shot")
        duration = shot.get("duration")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not math.isfinite(duration) or duration <= 0:
            raise NativeEpisodeExportError("Compiled film contains an invalid shot duration")
        count = max(1, math.ceil(duration * fps - 1e-9))
        frame_counts.append(count)
        total_frames += count
    if total_frames > int(fps * 60 * 60 * 2):
        raise NativeEpisodeExportError("Episode exceeds the two-hour native export safety limit")

    renders = episode_root / "renders"
    renders.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    destination = renders / f"episode-{token}.mp4"
    silent = renders / f"episode-{token}.silent.mp4" if include_audio and (episode_root / "audio.json").is_file() else destination
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-vcodec", "png", "-framerate", str(fps), "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(silent),
    ]
    process = None
    try:
        # Drain FFmpeg diagnostics to a regular file while frames are being
        # streamed. A PIPE can fill before stdin closes and deadlock the writer.
        with tempfile.TemporaryFile(mode="w+b") as stderr_file:
            process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=stderr_file,
            )
            for shot, count in zip(film["shots"], frame_counts):
                for index in range(count):
                    t = min(index / fps, float(shot["duration"]))
                    frame = stage.frame(shot, t, frame_index=index)
                    encoded = frame.encodeToData()
                    if encoded is None:
                        raise NativeEpisodeExportError("Skia failed to encode a native animation frame")
                    process.stdin.write(bytes(encoded))
            process.stdin.close()
            return_code = process.wait()
            stderr_file.seek(0)
            stderr = stderr_file.read()
            if return_code:
                raise NativeEpisodeExportError(
                    f"FFmpeg video encoding failed: {stderr.decode('utf-8', 'replace')[-2000:]}"
                )
        audio_report = None
        if audio_project is not None:
            audio_report = audio_project.render_project_audio(episode_root, silent, destination, total_frames)
            silent.unlink(missing_ok=True)
        return {
            "file": str(destination),
            "filename": destination.name,
            "fps": fps,
            "frames": total_frames,
            "duration": total_frames / fps,
            "audio_included": audio_report is not None,
            "audio": audio_report,
        }
    except Exception as exc:
        if process is not None:
            if process.poll() is None:
                process.kill()
                process.wait()
            if process.stdin is not None and not process.stdin.closed:
                try:
                    process.stdin.close()
                except OSError:
                    # FFmpeg may already have exited and closed its input pipe.
                    pass
        destination.unlink(missing_ok=True)
        silent.unlink(missing_ok=True)
        if isinstance(exc, (ValueError, NativeEpisodeExportError)):
            raise
        raise NativeEpisodeExportError(f"Native Episode export failed: {exc}") from exc
