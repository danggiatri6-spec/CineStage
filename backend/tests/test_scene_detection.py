from pathlib import Path

import pytest

from cinestage.execution.scene_detection import detect_scenes_and_contact_sheet


def test_scene_detection_rejects_invalid_limits_before_optional_import(tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"not a video")
    with pytest.raises(ValueError, match="positive"):
        detect_scenes_and_contact_sheet(source, tmp_path / "out", max_scenes=0)


def test_scene_detection_requires_existing_video(tmp_path):
    with pytest.raises(FileNotFoundError):
        detect_scenes_and_contact_sheet(tmp_path / "missing.mp4", tmp_path / "out")
