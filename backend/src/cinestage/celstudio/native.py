"""Thin, version-pinned facade over the native CelStudio project compiler and renderer."""
from __future__ import annotations
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any


class NativeCelStudioUnavailable(RuntimeError):
    """Native CelStudio runtime is not installed or lacks its required API."""


class NativeCelStudioRenderError(RuntimeError):
    """Native CelStudio could not render the requested frame."""


@dataclass(frozen=True, slots=True)
class NativeProjectResult:
    root: Path
    script: dict[str, Any]
    film: dict[str, Any] | None = None
    film_path: Path | None = None
    revision: int = 0
    stored_script: dict[str, Any] | None = None


class NativeCelStudioAdapter:
    """Delegate project semantics and pixels to CelStudio; never translate its schema."""

    REQUIRED = ("load", "load_raw", "check", "compile_project", "save")

    def __init__(self, project_module: ModuleType, stage_module: ModuleType | None = None):
        missing = [name for name in self.REQUIRED if not callable(getattr(project_module, name, None))]
        if missing:
            raise NativeCelStudioUnavailable("Missing native API: " + ", ".join(missing))
        self._project = project_module
        self._stage = stage_module

    @classmethod
    def from_installed_runtime(cls):
        try:
            project = import_module("celstudio.v2.project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable(
                "Install the pinned scorpile/CartoonAI runtime and its requirements to enable native CelStudio."
            ) from exc
        try:
            stage = import_module("celstudio.v2.stage")
        except ImportError:
            # Project editing/compilation remains usable without optional Skia renderer deps.
            stage = None
        return cls(project, stage)

    @staticmethod
    def _root(root):
        path = Path(root).expanduser().resolve()
        if path.name in ("script.json", "film.json"):
            path = path.parent
        if not path.is_dir() or not (path / "script.json").is_file():
            raise FileNotFoundError(f"Not a CelStudio project directory: {path}")
        return path

    def load(self, root):
        path = self._root(root)
        script = self._project.load(path)
        stored = self._project.load_raw(path)
        if not isinstance(script, dict) or not isinstance(stored, dict):
            raise TypeError("CelStudio load() returned a non-object")
        revision = stored.get("revision", 0)
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise TypeError("CelStudio stored script has an invalid revision")
        return NativeProjectResult(path, script, revision=revision, stored_script=stored)

    def load_raw(self, root):
        path = self._root(root)
        script = self._project.load_raw(path)
        if not isinstance(script, dict):
            raise TypeError("CelStudio load_raw() returned a non-object")
        revision = script.get("revision", 0)
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise TypeError("CelStudio stored script has an invalid revision")
        return NativeProjectResult(path, script, revision=revision, stored_script=script)

    def validate(self, root, script=None):
        path = self._root(root)
        value = self._project.load(path) if script is None else script
        errors = self._project.check(value, path)
        if not isinstance(errors, list):
            raise TypeError("CelStudio check() returned invalid diagnostics")
        return errors

    def compile(self, root):
        path = self._root(root)
        film, film_path = self._project.compile_project(path)
        stored = self._project.load_raw(path)
        revision = stored.get("revision", 0)
        return NativeProjectResult(path, self._project.load(path), film, Path(film_path),
                                   revision=revision, stored_script=stored)

    def render_frame(self, root, shot_id: str, time_seconds: float, width: int | None = None) -> bytes:
        """Render one native CelStudio frame as PNG bytes.

        Uses the exact schema-v2 compiled film, Stage compositor and Puppet rigs.
        Skia/Pillow are optional runtime dependencies; absence never blocks project APIs.
        """
        path = self._root(root)
        if self._stage is None or not callable(getattr(self._stage, "Stage", None)):
            raise NativeCelStudioUnavailable(
                "CelStudio renderer is unavailable. Install the pinned runtime with skia-python and Pillow."
            )
        film, _film_path = self._project.compile_project(path)
        if not isinstance(film, dict):
            raise NativeCelStudioRenderError("CelStudio compiler returned a non-object film")
        shots = film.get("shots")
        if not isinstance(shots, list):
            raise NativeCelStudioRenderError("Compiled CelStudio film has no shots array")
        shot = next((item for item in shots if isinstance(item, dict) and item.get("id") == shot_id), None)
        if shot is None:
            raise KeyError(f"Shot not found: {shot_id}")
        duration = shot.get("duration")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration <= 0:
            raise NativeCelStudioRenderError("Shot has an invalid duration")
        if not isinstance(time_seconds, (int, float)) or isinstance(time_seconds, bool):
            raise ValueError("time_seconds must be numeric")
        if time_seconds < 0 or time_seconds > duration:
            raise ValueError(f"time_seconds must be between 0 and {duration}")
        if width is not None and (not isinstance(width, int) or isinstance(width, bool) or not 64 <= width <= 3840):
            raise ValueError("width must be an integer between 64 and 3840")
        try:
            stage = self._stage.Stage(film, path, width=width)
            frame = stage.frame(shot, float(time_seconds), frame_index=round(float(time_seconds) * film["fps"]))
            encoded = frame.encodeToData()
            if encoded is None:
                raise NativeCelStudioRenderError("Skia failed to encode the rendered frame")
            return bytes(encoded)
        except (KeyError, ValueError, TypeError):
            raise
        except NativeCelStudioRenderError:
            raise
        except Exception as exc:
            raise NativeCelStudioRenderError(f"CelStudio frame render failed: {exc}") from exc

    def _preview_stage(self, root, script, shot_id):
        path = self._root(root)
        if self._stage is None or not callable(getattr(self._stage, "Stage", None)):
            raise NativeCelStudioUnavailable(
                "CelStudio Puppet IK requires the native Stage runtime with Skia/Pillow dependencies."
            )
        compile_script = getattr(self._project, "compile_script", None)
        if not callable(compile_script):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no compile_script API")
        film = compile_script(script, path)
        stage = self._stage.Stage(film, path)
        shot = next((item for item in film.get("shots", []) if item.get("id") == shot_id), None)
        if shot is None:
            raise KeyError(f"Shot not found: {shot_id}")
        return stage, shot

    def solve_hand_target(self, root, script, shot_id, actor_id, target_world, time_seconds, side):
        """Use the real compiled CelStudio Rig/Performer to solve native arm channels."""
        from .ik_solver import solve_hand_target_channels
        stage, shot = self._preview_stage(root, script, shot_id)
        performers = stage.performers(shot)
        performer = performers.get(actor_id)
        if performer is None:
            raise KeyError(f"Actor not found in shot: {actor_id}")
        return solve_hand_target_channels(
            performer.rig, performer, tuple(target_world), float(time_seconds), side
        )

    def resolve_actor_anchor(self, root, script, shot_id, actor_id, anchor_name, time_seconds):
        """Resolve a CelStudio Puppet anchor (hand_l, hand_r, face, head_top, etc.)."""
        stage, shot = self._preview_stage(root, script, shot_id)
        performer = stage.performers(shot).get(actor_id)
        if performer is None:
            raise KeyError(f"Actor not found in shot: {actor_id}")
        pose = performer.rig.pose(
            performer.values(float(time_seconds)),
            performer.wobble(float(time_seconds), performer.values(float(time_seconds)).get("facing", 1.0)),
        )
        if anchor_name not in pose:
            raise ValueError(f"Unknown CelStudio Puppet anchor: {anchor_name}")
        # Performer.anchor includes root transform, facing, scale, and actor rotation.
        return performer.anchor(anchor_name, float(time_seconds))

    def save(self, root, script, *, expected_revision=None):
        path = self._root(root)
        if not isinstance(script, dict):
            raise TypeError("CelStudio script must be an object")
        if expected_revision is None:
            raise ValueError("expected_revision is required for safe native project writes")
        if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        saved = self._project.save(path, script, expect_revision=expected_revision)
        stored = self._project.load_raw(path)
        revision = stored.get("revision", 0)
        return NativeProjectResult(path, saved, revision=revision, stored_script=stored)
