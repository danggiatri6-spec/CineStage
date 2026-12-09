"""Thin, version-pinned facade over the native CelStudio project compiler and renderer."""
from __future__ import annotations
import copy
import uuid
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

    @staticmethod
    def _series_root(root):
        path = Path(root).expanduser().resolve()
        if not path.is_dir() or not (path / "series.json").is_file():
            raise FileNotFoundError(f"Not a CelStudio Series directory: {path}")
        return path

    @staticmethod
    def _revision(value, label):
        revision = value.get("revision", 0) if isinstance(value, dict) else None
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise TypeError(f"CelStudio {label} has an invalid revision")
        return revision

    def load_series(self, root):
        path = self._series_root(root)
        loader = getattr(self._project, "load_series", None)
        if not callable(loader):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no load_series API")
        series = loader(path)
        if not isinstance(series, dict):
            raise TypeError("CelStudio load_series() returned a non-object")
        return {"root": path, "series": series, "revision": self._revision(series, "Series")}

    def save_series(self, root, series, *, expected_revision):
        path = self._series_root(root)
        if not isinstance(series, dict):
            raise TypeError("CelStudio Series must be an object")
        if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        saver = getattr(self._project, "save_series", None)
        if not callable(saver):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no save_series API")
        saved = saver(path, series, expect_revision=expected_revision)
        return {"root": path, "series": saved, "revision": self._revision(saved, "saved Series")}

    def list_episodes(self, root):
        path = self._series_root(root)
        ids_fn = getattr(self._project, "episode_ids", None)
        info_fn = getattr(self._project, "episode_info", None)
        if not callable(ids_fn) or not callable(info_fn):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no Episode listing APIs")
        ids = ids_fn(path)
        infos = info_fn(path)
        if not isinstance(ids, list) or not isinstance(infos, list):
            raise TypeError("CelStudio Episode listing returned invalid data")
        allowed = set(ids)
        return [item for item in infos if isinstance(item, dict) and item.get("id") in allowed]

    def validate_series_library(self, root):
        """Run CelStudio's native Library validator against the trusted Series asset root."""
        path = self._series_root(root)
        loader = getattr(self._project, "load_series", None)
        validator = getattr(self._project, "check_library", None)
        library_of = getattr(self._project, "library_of", None)
        if not all(callable(fn) for fn in (loader, validator, library_of)):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native Series Library validation API")
        series = loader(path)
        diagnostics = validator(path, library_of(series))
        if not isinstance(diagnostics, list):
            raise TypeError("CelStudio check_library() returned invalid diagnostics")
        return diagnostics

    def series_library_catalogue(self, root, *, q="", kind=None, used=None, episode=None, limit=200, offset=0):
        """Delegate filtering and cross-Episode usage aggregation to CelStudio."""
        path = self._series_root(root)
        catalogue = getattr(self._project, "library_catalogue", None)
        if not callable(catalogue):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no library_catalogue API")
        if kind is not None and kind not in {"characters", "sets", "props"}:
            raise ValueError("kind must be characters, sets or props")
        if used is not None and not isinstance(used, bool):
            raise ValueError("used must be a boolean or null")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ValueError("offset must be a non-negative integer")
        result = catalogue(path, q=q, kind=kind, used=used, episode=episode, limit=limit, offset=offset)
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise TypeError("CelStudio library_catalogue() returned invalid data")
        return result

    def series_library_usage(self, root):
        """Return CelStudio's authoritative usage map for all library assets and Episodes."""
        path = self._series_root(root)
        usage = getattr(self._project, "series_usage", None)
        if not callable(usage):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no series_usage API")
        result = usage(path)
        if not isinstance(result, dict):
            raise TypeError("CelStudio series_usage() returned invalid data")
        return result

    def series_asset_usage(self, root, kind, asset_id):
        """Find every Episode reference before a Director attempts to retire a library asset."""
        path = self._series_root(root)
        usage = getattr(self._project, "usage_in_series", None)
        if not callable(usage):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no usage_in_series API")
        native_kind = {"character": "characters", "environment": "sets", "prop": "props"}.get(kind, kind)
        if native_kind not in {"characters", "sets", "props"}:
            raise ValueError("kind must be characters, sets or props")
        result = usage(path, native_kind, asset_id)
        if not isinstance(result, list):
            raise TypeError("CelStudio usage_in_series() returned invalid data")
        return result

    def _episode_root(self, root, episode_id):
        series_root = self._series_root(root)
        if not isinstance(episode_id, str) or not episode_id or episode_id in (".", "..") or "/" in episode_id or "\\" in episode_id:
            raise ValueError("Invalid Episode id")
        ids_fn = getattr(self._project, "episode_ids", None)
        if not callable(ids_fn):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no episode_ids API")
        if episode_id not in ids_fn(series_root):
            raise FileNotFoundError(f"CelStudio Episode not found: {episode_id}")
        episode = (series_root / "episodes" / episode_id).resolve()
        if series_root not in episode.parents or not (episode / "script.json").is_file():
            raise FileNotFoundError(f"Invalid CelStudio Episode directory: {episode_id}")
        return episode

    def render_episode_frame(self, root, episode_id, shot_id, time_seconds=0.0, width=None):
        """Render a Series Episode frame through the same pinned CelStudio Stage compositor."""
        episode_root = self._episode_root(root, episode_id)
        return self.render_frame(episode_root, shot_id, time_seconds, width)

    def action_catalogue(self):
        """Return the pinned CelStudio verb/channel catalogue used by native Script authoring."""
        catalogue = getattr(self._project, "catalogue", None)
        if not callable(catalogue):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no action catalogue API")
        result = catalogue()
        if not isinstance(result, dict):
            raise TypeError("CelStudio catalogue() returned a non-object")
        for key in ("verbs", "channels", "expressions", "eases"):
            if key not in result:
                raise TypeError(f"CelStudio catalogue() is missing {key}")
        if not isinstance(result["verbs"], dict) or not isinstance(result["channels"], dict):
            raise TypeError("CelStudio catalogue() returned invalid verbs or channels")
        if not isinstance(result["expressions"], list) or not isinstance(result["eases"], list):
            raise TypeError("CelStudio catalogue() returned invalid expressions or eases")
        return copy.deepcopy(result)

    def compile_episode_timeline(self, root, episode_id):
        """Compile the effective Episode script through CelStudio for native Stage timeline inspection."""
        path = self._episode_root(root, episode_id)
        loaded = self.load_episode(root, episode_id)
        compiler = getattr(self._project, "compile_script", None)
        if not callable(compiler):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no compile_script API")
        film = compiler(loaded["script"], path)
        if not isinstance(film, dict) or not isinstance(film.get("shots"), list):
            raise TypeError("CelStudio compile_script() returned an invalid timeline film")
        return {"episode_id": episode_id, "revision": loaded["revision"], "fps": film.get("fps"),
                "width": film.get("width"), "height": film.get("height"),
                "duration": sum(float(s.get("duration", 0)) for s in film["shots"] if isinstance(s, dict)),
                "shots": film["shots"], "film": film}

    def patch_episode_timeline(self, root, episode_id, operations, *, expected_revision):
        """Apply a small, explicit set of edits to the native Episode Script, then validate and save."""
        import copy
        import math

        if not isinstance(operations, list) or not operations:
            raise ValueError("operations must be a non-empty list")
        loaded = self.load_episode(root, episode_id)
        if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        script = copy.deepcopy(loaded["script"])
        shots = script.get("shots")
        if not isinstance(shots, list):
            raise TypeError("CelStudio Script shots must be a list")
        by_id = {shot.get("id"): shot for shot in shots if isinstance(shot, dict) and isinstance(shot.get("id"), str)}
        if len(by_id) != len(shots):
            raise ValueError("Every shot must be an object with a unique string id")

        for index, operation in enumerate(operations):
            if not isinstance(operation, dict):
                raise ValueError(f"operations[{index}] must be an object")
            kind = operation.get("type")
            if kind == "set_shot_duration":
                if set(operation) != {"type", "shot_id", "duration"}:
                    raise ValueError(f"operations[{index}] has unsupported fields")
                shot_id, duration = operation["shot_id"], operation["duration"]
                if shot_id not in by_id:
                    raise KeyError(f"Shot not found: {shot_id}")
                if (not isinstance(duration, (int, float)) or isinstance(duration, bool)
                        or not math.isfinite(duration) or not 0.05 <= duration <= 3600):
                    raise ValueError("duration must be a finite number between 0.05 and 3600 seconds")
                by_id[shot_id]["duration"] = float(duration)
            elif kind == "reorder_shots":
                if set(operation) != {"type", "shot_ids"}:
                    raise ValueError(f"operations[{index}] has unsupported fields")
                shot_ids = operation["shot_ids"]
                current_ids = [shot["id"] for shot in shots]
                if (not isinstance(shot_ids, list) or len(shot_ids) != len(current_ids)
                        or any(not isinstance(item, str) for item in shot_ids)
                        or len(set(shot_ids)) != len(shot_ids)
                        or set(shot_ids) != set(current_ids)):
                    raise ValueError("shot_ids must contain every existing shot id exactly once")
                ordered = {shot["id"]: shot for shot in shots}
                shots[:] = [ordered[item] for item in shot_ids]
                by_id = {shot["id"]: shot for shot in shots}
            elif kind in ("add_action", "update_action", "remove_action"):
                allowed = {
                    "add_action": {"type", "shot_id", "action", "index"},
                    "update_action": {"type", "shot_id", "index", "action"},
                    "remove_action": {"type", "shot_id", "index"},
                }[kind]
                required = allowed - ({"index"} if kind == "add_action" else set())
                if not required.issubset(operation) or not set(operation).issubset(allowed):
                    raise ValueError(f"operations[{index}] has missing or unsupported fields")
                shot_id = operation["shot_id"]
                if shot_id not in by_id:
                    raise KeyError(f"Shot not found: {shot_id}")
                actions = by_id[shot_id].setdefault("actions", [])
                if not isinstance(actions, list):
                    raise TypeError(f"Shot {shot_id} actions must be a list")
                action_index = operation.get("index", len(actions))
                if not isinstance(action_index, int) or isinstance(action_index, bool):
                    raise ValueError("action index must be an integer")
                if kind == "add_action":
                    action = operation["action"]
                    if not isinstance(action, dict) or not isinstance(action.get("on"), str) or not isinstance(action.get("do"), str):
                        raise ValueError("action must be an object with string on and do fields")
                    if not 0 <= action_index <= len(actions):
                        raise ValueError("add_action index is outside the action list")
                    actions.insert(action_index, copy.deepcopy(action))
                elif kind == "update_action":
                    action = operation["action"]
                    if not isinstance(action, dict) or not isinstance(action.get("on"), str) or not isinstance(action.get("do"), str):
                        raise ValueError("action must be an object with string on and do fields")
                    if not 0 <= action_index < len(actions):
                        raise ValueError("update_action index is outside the action list")
                    actions[action_index] = copy.deepcopy(action)
                else:
                    if not 0 <= action_index < len(actions):
                        raise ValueError("remove_action index is outside the action list")
                    actions.pop(action_index)
            else:
                raise ValueError(f"Unsupported timeline operation: {kind}")

        path = self._episode_root(root, episode_id)
        checker = getattr(self._project, "check", None)
        compiler = getattr(self._project, "compile_script", None)
        if not callable(checker) or not callable(compiler):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime lacks Script validation or compilation APIs")
        errors = checker(script, path)
        if not isinstance(errors, list):
            raise TypeError("CelStudio check() returned invalid diagnostics")
        if errors:
            raise errors[0]
        film = compiler(script, path)
        if not isinstance(film, dict) or not isinstance(film.get("shots"), list):
            raise TypeError("CelStudio compile_script() returned an invalid timeline film")

        # expect_revision protects against concurrent edits between the read and this write.
        self.save_episode(root, episode_id, script, expected_revision=expected_revision)
        return self.compile_episode_timeline(root, episode_id)

    def load_episode(self, root, episode_id):
        path = self._episode_root(root, episode_id)
        result = self.load(path)
        return {"root": path, "script": result.script, "stored_script": result.stored_script,
                "revision": result.revision}

    def save_episode(self, root, episode_id, script, *, expected_revision):
        path = self._episode_root(root, episode_id)
        return self.save(path, script, expected_revision=expected_revision)

    def load_episode_audio(self, root, episode_id):
        """Load the versioned native AudioProject for one trusted Series Episode."""
        import json
        from fractions import Fraction

        path = self._episode_root(root, episode_id)
        try:
            audio_project = import_module("celstudio.v2.audio_project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native audio project module") from exc
        target = path / "audio.json"
        if not target.is_file():
            script = self.load_episode(root, episode_id)["script"]
            try:
                fps = Fraction(str(script.get("fps", 24))).limit_denominator(100000)
            except (ValueError, ZeroDivisionError):
                fps = Fraction(24, 1)
            return {
                "audio_project": {
                    "schema_version": 1,
                    "fps_num": fps.numerator,
                    "fps_den": fps.denominator,
                    "sample_rate": 48000,
                    "channels": 2,
                    "tracks": [],
                },
                "revision": 0,
            }
        stored = audio_project.load_project(path)
        data = json.loads(target.read_text(encoding="utf-8"))
        return {"audio_project": data, "revision": stored.revision}

    def save_episode_audio(self, root, episode_id, audio_data, *, expected_revision):
        """Persist an Episode AudioProject using its own optimistic revision stream."""
        if not isinstance(audio_data, dict):
            raise TypeError("native audio project must be an object")
        if "revision" in audio_data:
            raise ValueError("audio project revision is server-managed")
        if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        path = self._episode_root(root, episode_id)
        try:
            audio_project = import_module("celstudio.v2.audio_project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native audio project module") from exc
        timeline = audio_project._timeline_from_data(path, audio_data)
        saved = audio_project.save_project(path, timeline, expected_revision=expected_revision)
        import json
        persisted = json.loads((path / "audio.json").read_text(encoding="utf-8"))
        return {"audio_project": persisted, "revision": saved.revision}

    def edit_episode_audio(self, root, episode_id, operations, *, expected_revision):
        """Apply ID-addressed native audio timeline edits with revision protection."""
        path = self._episode_root(root, episode_id)
        try:
            audio_project = import_module("celstudio.v2.audio_project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native audio editing API") from exc
        saved = audio_project.edit_project(path, operations, expected_revision)
        import json
        persisted = json.loads((path / "audio.json").read_text(encoding="utf-8"))
        return {"audio_project": persisted, "revision": saved.revision}

    def restore_episode_audio_history(self, root, episode_id, direction, *, expected_revision):
        """Restore a bounded native audio timeline snapshot as a new revision."""
        path = self._episode_root(root, episode_id)
        try:
            audio_project = import_module("celstudio.v2.audio_project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native audio history API") from exc
        saved = audio_project.restore_history(path, direction, expected_revision)
        import json
        persisted = json.loads((path / "audio.json").read_text(encoding="utf-8"))
        return {"audio_project": persisted, "revision": saved.revision}

    def episode_audio_waveform(self, root, episode_id, media_relative_path, buckets=1000):
        """Read bounded waveform peaks for one project-owned Episode audio asset."""
        path = self._episode_root(root, episode_id)
        try:
            audio_project = import_module("celstudio.v2.audio_project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native waveform API") from exc
        return audio_project.waveform_peaks(path, media_relative_path, buckets=buckets)

    def import_episode_audio_media(self, root, episode_id, source):
        """Import uploaded media into a normalized, project-owned Episode WAV asset."""
        path = self._episode_root(root, episode_id)
        try:
            audio_project = import_module("celstudio.v2.audio_project")
        except ImportError as exc:
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no native audio import API") from exc
        relative = f"audio/imports/{uuid.uuid4().hex}.wav"
        return audio_project.import_media(path, source, relative)

    def episode_audio_media_path(self, root, episode_id, media_relative_path):
        """Resolve one imported WAV asset without allowing paths outside its Episode."""
        path = self._episode_root(root, episode_id)
        if not isinstance(media_relative_path, str) or not media_relative_path:
            raise ValueError("media_path must be a non-empty Episode-relative path")
        candidate = Path(media_relative_path)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("media_path must stay inside the Episode workspace")
        resolved = (path / candidate).resolve()
        try:
            resolved.relative_to(path)
        except ValueError:
            raise ValueError("media_path escapes the Episode workspace") from None
        if not resolved.is_file() or resolved.suffix.lower() != ".wav":
            raise FileNotFoundError("Episode audio media must be an imported WAV asset")
        return resolved

    def create_episode(self, root, episode_id, title=""):
        path = self._series_root(root)
        creator = getattr(self._project, "create_episode", None)
        if not callable(creator):
            raise NativeCelStudioUnavailable("Pinned CelStudio runtime has no create_episode API")
        created = creator(path, episode_id, title)
        created_path = Path(created).expanduser().resolve()
        expected_parent = (path / "episodes").resolve()
        if created_path.parent != expected_parent or created_path.name not in self._project.episode_ids(path):
            raise RuntimeError("CelStudio created an Episode outside the Series")
        return self.load_episode(path, created_path.name)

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


    def iter_shot_frames(self, root, shot_id: str, width: int | None = None):
        """Yield every frame of one compiled CelStudio shot as (frame_index, PNG bytes).

        Compilation and Stage construction happen once per shot, not once per frame.
        The half-open time interval [0, duration) avoids duplicating the next shot's
        boundary frame; ceil(duration * fps) gives the correct final partial frame.
        """
        import math

        path = self._root(root)
        if self._stage is None or not callable(getattr(self._stage, "Stage", None)):
            raise NativeCelStudioUnavailable(
                "CelStudio renderer is unavailable. Install the pinned runtime with skia-python and Pillow."
            )
        if width is not None and (
            not isinstance(width, int) or isinstance(width, bool) or not 64 <= width <= 3840
        ):
            raise ValueError("width must be an integer between 64 and 3840")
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
        fps = film.get("fps")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not math.isfinite(duration) or duration <= 0:
            raise NativeCelStudioRenderError("Shot has an invalid duration")
        if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not math.isfinite(fps) or fps <= 0:
            raise NativeCelStudioRenderError("Compiled film has an invalid FPS")
        frame_count = math.ceil(duration * fps)
        try:
            stage = self._stage.Stage(film, path, width=width)
            for frame_index in range(frame_count):
                time_seconds = frame_index / fps
                frame = stage.frame(shot, time_seconds, frame_index=frame_index)
                encoded = frame.encodeToData()
                if encoded is None:
                    raise NativeCelStudioRenderError(
                        f"Skia failed to encode frame {frame_index}"
                    )
                yield frame_index, bytes(encoded)
        except (KeyError, ValueError, TypeError):
            raise
        except NativeCelStudioRenderError:
            raise
        except Exception as exc:
            raise NativeCelStudioRenderError(
                f"CelStudio shot frame render failed: {exc}"
            ) from exc
