"""Thin, version-pinned facade over the native CelStudio project compiler."""
from __future__ import annotations
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any


class NativeCelStudioUnavailable(RuntimeError):
    """Native CelStudio runtime is not installed or lacks its required API."""


@dataclass(frozen=True, slots=True)
class NativeProjectResult:
    root: Path
    script: dict[str, Any]
    film: dict[str, Any] | None = None
    film_path: Path | None = None


class NativeCelStudioAdapter:
    """Delegate project semantics to celstudio.v2.project; do not translate its schema."""

    REQUIRED = ("load", "load_raw", "check", "compile_project", "save")

    def __init__(self, project_module: ModuleType):
        missing = [name for name in self.REQUIRED if not callable(getattr(project_module, name, None))]
        if missing:
            raise NativeCelStudioUnavailable("Missing native API: " + ", ".join(missing))
        self._project = project_module

    @classmethod
    def from_installed_runtime(cls):
        try:
            return cls(import_module("celstudio.v2.project"))
        except ImportError as exc:
            raise NativeCelStudioUnavailable(
                "Install the pinned scorpile/CartoonAI runtime and its requirements to enable native CelStudio."
            ) from exc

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
        if not isinstance(script, dict):
            raise TypeError("CelStudio load() returned a non-object")
        return NativeProjectResult(path, script)

    def load_raw(self, root):
        path = self._root(root)
        script = self._project.load_raw(path)
        if not isinstance(script, dict):
            raise TypeError("CelStudio load_raw() returned a non-object")
        return NativeProjectResult(path, script)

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
        return NativeProjectResult(path, self._project.load(path), film, Path(film_path))

    def save(self, root, script, *, expected_revision=None):
        path = self._root(root)
        if not isinstance(script, dict):
            raise TypeError("CelStudio script must be an object")
        saved = self._project.save(path, script, expect_revision=expected_revision)
        return NativeProjectResult(path, saved)
