"""Real pinned CelStudio -> Skia -> FFmpeg MP4 integration gate."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from cinestage.celstudio.native import NativeCelStudioAdapter
from cinestage.celstudio.render_export import render_episode_video


PROJECT_ROOT = os.environ.get("CINESTAGE_CELSTUDIO_PROJECT_ROOT")
pytestmark = pytest.mark.skipif(
    not PROJECT_ROOT,
    reason="requires the pinned CelStudio project fixture provisioned by bootstrap",
)


def test_pinned_celstudio_renders_real_mp4_and_ffprobe_validates_it(tmp_path: Path) -> None:
    project_root = Path(PROJECT_ROOT).resolve()
    assert (project_root / "script.json").is_file()
    assert shutil.which("ffmpeg"), "CI must install FFmpeg"
    ffprobe = shutil.which("ffprobe")
    assert ffprobe, "CI must install ffprobe"

    adapter = NativeCelStudioAdapter.from_installed_runtime()
    module_path = Path(adapter._project.__file__).resolve()
    source_root = Path(os.environ["CINESTAGE_CELSTUDIO_SOURCE_ROOT"]).resolve()
    assert module_path.is_relative_to(source_root), (
        f"Expected patched CelStudio at {source_root}, imported {module_path}"
    )

    # Work on an isolated copy. Keep one real authored shot to make the CI gate
    # fast while exercising actual project assets, Puppet/Stage and FFmpeg.
    series_root = tmp_path / "mp4-smoke-series"
    shutil.copytree(project_root, series_root)
    script_path = series_root / "script.json"
    script = json.loads(script_path.read_text(encoding="utf-8"))
    shots = script.get("shots")
    assert isinstance(shots, list) and shots, "fixture must contain at least one shot"
    script["shots"] = shots[:1]
    script_path.write_text(
        json.dumps(script, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )

    converter = getattr(adapter._project, "convert_series", None)
    if not callable(converter):
        pytest.fail("Pinned CelStudio project module has no convert_series API")
    converter(series_root)

    result = render_episode_video(
        adapter, series_root, "ep01", width=320, include_audio=False
    )
    output = Path(result["file"])
    assert output.is_file() and output.stat().st_size > 1024
    assert result["frames"] > 0
    assert result["audio_included"] is False

    probe = subprocess.run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration,format_name:stream=codec_type,codec_name,width,height,avg_frame_rate,nb_frames",
            "-of", "json", str(output),
        ],
        check=True, capture_output=True, text=True,
    )
    metadata = json.loads(probe.stdout)
    streams = metadata.get("streams", [])
    video = [stream for stream in streams if stream.get("codec_type") == "video"]
    assert len(video) == 1, metadata
    assert video[0]["codec_name"] == "h264", metadata
    assert video[0]["width"] == 320, metadata
    assert video[0]["height"] > 0 and video[0]["height"] % 2 == 0, metadata
    assert video[0]["avg_frame_rate"] == f"{result['fps']}/1", metadata
    assert int(video[0]["nb_frames"]) == result["frames"], metadata
    assert not [stream for stream in streams if stream.get("codec_type") == "audio"], metadata

    duration = float(metadata["format"]["duration"])
    assert abs(duration - result["duration"]) <= 1.0 / result["fps"], metadata
