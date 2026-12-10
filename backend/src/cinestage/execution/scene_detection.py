"""CPU-only scene detection and contact-sheet extraction.

PySceneDetect/OpenCV are optional CPU dependencies. No model weights or GPU
runtime are downloaded or initialized by this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any


@dataclass(frozen=True)
class SceneFrame:
    scene_number: int
    frame_number: int
    timestamp_seconds: float
    image_path: str


@dataclass(frozen=True)
class SceneDetectionResult:
    video_path: str
    frame_rate: float
    scene_count: int
    frames: tuple[SceneFrame, ...]
    contact_sheet_path: str


def detect_scenes_and_contact_sheet(
    video_path: str | Path,
    output_dir: str | Path,
    *,
    threshold: float = 27.0,
    min_scene_len: int = 15,
    max_scenes: int = 24,
    samples_per_scene: int = 3,
    columns: int = 3,
    thumbnail_width: int = 320,
) -> SceneDetectionResult:
    """Detect cuts and save first/middle/last representative frames plus a JPEG sheet.

    This is a bounded CPU preprocessing step. It deliberately does not perform
    semantic/identity recognition; send the resulting sheet to a remote VLM.
    """
    if threshold <= 0 or min_scene_len < 1 or max_scenes < 1:
        raise ValueError("threshold, min_scene_len and max_scenes must be positive")
    if samples_per_scene not in {1, 2, 3} or columns < 1 or thumbnail_width < 64:
        raise ValueError("invalid sampling or contact-sheet dimensions")
    source = Path(video_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    target = Path(output_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", source.stem)[:64] or "video"

    try:
        import cv2
        from scenedetect import ContentDetector, SceneManager, open_video
        from scenedetect.frame_timecode import FrameTimecode
    except ImportError as exc:
        raise RuntimeError(
            "CPU scene detection requires the optional dependency: "
            "pip install 'cinestage-backend[video]'"
        ) from exc

    video = open_video(str(source))
    fps = float(video.frame_rate)
    if fps <= 0:
        raise ValueError("video reports an invalid frame rate")
    manager = SceneManager()
    manager.add_detector(ContentDetector(threshold=threshold, min_scene_len=min_scene_len))
    manager.detect_scenes(video, show_progress=False)
    scenes = manager.get_scene_list()
    if not scenes:
        # A valid video with no detected cuts is one scene.
        from scenedetect.frame_timecode import FrameTimecode
        start = FrameTimecode(0, fps=fps)
        end = video.duration
        scenes = [(start, end)]
    scenes = scenes[:max_scenes]
    frames: list[SceneFrame] = []
    thumbnails = []
    for scene_index, (start, end) in enumerate(scenes, start=1):
        first, last = int(start.get_frames()), max(int(start.get_frames()), int(end.get_frames()) - 1)
        if samples_per_scene == 1:
            sample_numbers = [(first + last) // 2]
        elif samples_per_scene == 2:
            sample_numbers = [first, last]
        else:
            sample_numbers = [first, (first + last) // 2, last]
        for sample_index, frame_number in enumerate(dict.fromkeys(sample_numbers), start=1):
            video.seek(FrameTimecode(frame_number, fps=fps))
            ok, frame = video.read()
            if not ok or frame is None:
                continue
            filename = f"{safe_stem}-scene-{scene_index:03d}-frame-{frame_number:09d}.jpg"
            image_path = target / filename
            if not cv2.imwrite(str(image_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88]):
                raise IOError(f"could not write extracted frame: {image_path}")
            height, width = frame.shape[:2]
            thumb_height = max(1, round(height * thumbnail_width / width))
            thumbnails.append(cv2.resize(frame, (thumbnail_width, thumb_height)))
            frames.append(SceneFrame(scene_index, frame_number, frame_number / fps, str(image_path)))
    if not thumbnails:
        raise RuntimeError("scene detection completed but no representative frames could be decoded")
    cell_w = thumbnail_width
    cell_h = max(item.shape[0] for item in thumbnails)
    rows = (len(thumbnails) + columns - 1) // columns
    sheet = __import__("numpy").zeros((rows * cell_h, columns * cell_w, 3), dtype="uint8")
    for index, thumb in enumerate(thumbnails):
        y, x = divmod(index, columns)
        sheet[y * cell_h:y * cell_h + thumb.shape[0], x * cell_w:x * cell_w + cell_w] = thumb
    contact_path = target / f"{safe_stem}-contact-sheet.jpg"
    if not cv2.imwrite(str(contact_path), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 88]):
        raise IOError(f"could not write contact sheet: {contact_path}")
    return SceneDetectionResult(
        video_path=str(source), frame_rate=fps, scene_count=len(scenes),
        frames=tuple(frames), contact_sheet_path=str(contact_path),
    )
