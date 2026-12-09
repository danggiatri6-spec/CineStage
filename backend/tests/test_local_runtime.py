from types import SimpleNamespace

from cinestage.runtime_contracts import RuntimeHealth
from cinestage import local_runtime


def _project():
    return SimpleNamespace(
        load=lambda *_: {},
        load_raw=lambda *_: {},
        check=lambda *_: [],
        compile_project=lambda *_: ({}, "film.json"),
        save=lambda *_: {},
    )


def _stage():
    return SimpleNamespace(Stage=object)


def _audio():
    return SimpleNamespace(
        load_project=lambda *_: {},
        save_project=lambda *_: {},
        render_project_audio=lambda *_: {},
    )


def test_local_runtime_reports_only_verified_native_capabilities(monkeypatch):
    modules = {
        "celstudio.v2.project": _project(),
        "celstudio.v2.stage": _stage(),
        "celstudio.v2.audio_project": _audio(),
    }
    monkeypatch.setattr(local_runtime, "import_module", lambda name: modules[name])
    monkeypatch.setattr(local_runtime.shutil, "which", lambda name: "/usr/bin/ffmpeg")

    adapter = local_runtime.LocalRuntimeAdapter(runtime_id="desktop-test", version="0.2")
    descriptor = adapter.describe()

    assert descriptor.deployment == "desktop_local"
    assert descriptor.engine_id == "celstudio"
    assert descriptor.supports("native_project_edit")
    assert descriptor.supports("native_render")
    assert descriptor.supports("native_audio")
    assert descriptor.supports("native_mp4_export")
    assert not descriptor.supports("cloud_sync")


def test_local_runtime_degrades_without_optional_render_audio_or_ffmpeg(monkeypatch):
    modules = {"celstudio.v2.project": _project()}
    monkeypatch.setattr(local_runtime, "import_module", lambda name: modules[name])
    monkeypatch.setattr(local_runtime.shutil, "which", lambda _name: None)

    descriptor = local_runtime.LocalRuntimeAdapter().describe()

    assert descriptor.supports("native_project_edit")
    assert not descriptor.supports("native_render")
    assert not descriptor.supports("native_audio")
    assert not descriptor.supports("native_mp4_export")
    assert descriptor.unavailable_reason("native_mp4_export")


def test_local_runtime_health_reflects_core_engine_not_optional_ai_or_media(monkeypatch):
    modules = {"celstudio.v2.project": _project()}
    monkeypatch.setattr(local_runtime, "import_module", lambda name: modules[name])
    monkeypatch.setattr(local_runtime.shutil, "which", lambda _name: None)

    health = local_runtime.LocalRuntimeAdapter().health()

    assert isinstance(health, RuntimeHealth)
    assert health.healthy is True
    assert health.message is None


def test_local_runtime_health_fails_closed_when_celstudio_is_missing(monkeypatch):
    monkeypatch.setattr(local_runtime, "import_module", lambda _name: (_ for _ in ()).throw(ImportError()))
    monkeypatch.setattr(local_runtime.shutil, "which", lambda _name: None)

    health = local_runtime.LocalRuntimeAdapter().health()

    assert health.healthy is False
    assert health.message == "CelStudio project runtime is unavailable"
