from pathlib import Path
from types import ModuleType, SimpleNamespace
import json
import pytest
from cinestage.celstudio.native import NativeCelStudioAdapter, NativeCelStudioUnavailable


@pytest.fixture
def project_dir(tmp_path):
    (tmp_path / "script.json").write_text(json.dumps({"id": "demo", "shots": []}), encoding="utf-8")
    return tmp_path


def fake_module():
    module = ModuleType("fake_celstudio_project")
    def load(root):
        return json.loads((Path(root) / "script.json").read_text(encoding="utf-8"))
    module.load = load
    module.load_raw = load
    module.check = lambda script, root: []
    module.compile_project = lambda root: ({"id": "demo", "fps": 24, "shots": []}, Path(root) / "film.json")
    module.save = lambda root, script, expect_revision=None: {**script, "revision": 4}
    return module


def test_native_adapter_delegates_load_and_compile(project_dir):
    adapter = NativeCelStudioAdapter(fake_module())
    assert adapter.load(project_dir).script["id"] == "demo"
    result = adapter.compile(project_dir)
    assert result.film == {"id": "demo", "fps": 24, "shots": []}
    assert result.film_path == project_dir / "film.json"


def test_native_adapter_passes_expected_revision(project_dir):
    module, seen = fake_module(), {}
    def save(root, script, expect_revision=None):
        seen["revision"] = expect_revision
        return script
    module.save = save
    NativeCelStudioAdapter(module).save(project_dir, {"id": "demo"}, expected_revision=3)
    assert seen["revision"] == 3


def test_native_adapter_rejects_incomplete_runtime():
    with pytest.raises(NativeCelStudioUnavailable):
        NativeCelStudioAdapter(ModuleType("empty"))


def test_native_renderer_renders_native_stage_frame(project_dir):
    project = fake_module()
    project.compile_project = lambda root: ({
        "fps": 24, "shots": [{"id": "s1", "duration": 2.0}]
    }, Path(root) / "film.json")
    class Encoded:
        def encodeToData(self):
            return b"PNG-FRAME"
    class FakeStage:
        def __init__(self, film, root, width=None):
            assert film["shots"][0]["id"] == "s1"
            assert width == 640
        def frame(self, shot, t, frame_index=0):
            assert t == 1.25
            assert frame_index == 30
            return Encoded()
    stage = ModuleType("fake_stage")
    stage.Stage = FakeStage
    adapter = NativeCelStudioAdapter(project, stage)
    assert adapter.render_frame(project_dir, "s1", 1.25, 640) == b"PNG-FRAME"


def test_native_renderer_validates_shot_and_time(project_dir):
    project = fake_module()
    project.compile_project = lambda root: ({"fps": 24, "shots": [
        {"id": "s1", "duration": 2.0}]}, Path(root) / "film.json")
    stage = ModuleType("fake_stage")
    stage.Stage = lambda *args, **kwargs: pytest.fail("must not render invalid time")
    adapter = NativeCelStudioAdapter(project, stage)
    with pytest.raises(ValueError):
        adapter.render_frame(project_dir, "s1", 3.0)
    with pytest.raises(KeyError):
        adapter.render_frame(project_dir, "missing", 1.0)


def test_native_episode_timeline_patch_is_revision_safe_and_preserves_shots(tmp_path):
    series_root = tmp_path / "series"
    episode_root = series_root / "episodes" / "ep-01"
    episode_root.mkdir(parents=True)
    (series_root / "series.json").write_text('{"kind":"series","id":"series","revision":1}', encoding="utf-8")
    original = {
        "kind": "script", "schema_version": 2, "id": "ep-01", "revision": 2,
        "fps": 24, "width": 1920, "height": 1080,
        "shots": [
            {"id": "s1", "duration": 3.0, "actions": [{"on": "actor", "do": "wave", "t": 1}]},
            {"id": "s2", "duration": 4.0, "actions": []},
        ],
        "cinestage_extension": {"preserve": True},
    }
    (episode_root / "script.json").write_text(json.dumps(original), encoding="utf-8")

    project = ModuleType("fake_series_project")
    project.episode_ids = lambda root: ["ep-01"]
    project.load = lambda root: json.loads((Path(root) / "script.json").read_text(encoding="utf-8"))
    project.load_raw = project.load
    project.check = lambda script, root: []
    project.compile_project = lambda root: ({"shots": []}, Path(root) / "film.json")
    project.compile_script = lambda script, root: {"schema_version": 2, "fps": 24,
        "shots": [{"id": shot["id"], "duration": shot["duration"]} for shot in script["shots"]]}
    def save(root, script, expect_revision=None):
        persisted = json.loads((Path(root) / "script.json").read_text(encoding="utf-8"))
        if persisted.get("revision", 0) != expect_revision:
            raise type("ScriptError", (Exception,), {})("stale revision")
        saved = dict(script)
        saved["revision"] = expect_revision + 1
        (Path(root) / "script.json").write_text(json.dumps(saved), encoding="utf-8")
        return saved
    project.save = save

    adapter = NativeCelStudioAdapter(project)
    timeline = adapter.patch_episode_timeline(series_root, "ep-01", [
        {"type": "set_shot_duration", "shot_id": "s1", "duration": 2.25},
        {"type": "reorder_shots", "shot_ids": ["s2", "s1"]},
    ], expected_revision=2)
    assert timeline["revision"] == 3
    assert [(shot["id"], shot["duration"]) for shot in timeline["shots"]] == [
        ("s2", 4.0), ("s1", 2.25)
    ]
    saved = json.loads((episode_root / "script.json").read_text(encoding="utf-8"))
    assert saved["cinestage_extension"] == {"preserve": True}
    assert saved["shots"][1]["actions"] == original["shots"][0]["actions"]
    with pytest.raises(ValueError, match="shot_ids must contain every existing"):
        adapter.patch_episode_timeline(series_root, "ep-01", [
            {"type": "reorder_shots", "shot_ids": ["s1", "s1"]}
        ], expected_revision=3)
    with pytest.raises(Exception, match="stale revision"):
        adapter.patch_episode_timeline(series_root, "ep-01", [
            {"type": "set_shot_duration", "shot_id": "s1", "duration": 2.0}
        ], expected_revision=2)


def test_native_episode_action_edits_preserve_order_and_camera_actions(tmp_path):
    series_root = tmp_path / "series"
    episode_root = series_root / "episodes" / "ep-01"
    episode_root.mkdir(parents=True)
    (series_root / "series.json").write_text('{"kind":"series","id":"series","revision":1}', encoding="utf-8")
    script = {"kind":"script","schema_version":2,"id":"ep-01","revision":1,"fps":24,
        "shots":[{"id":"s1","duration":4.0,"actions":[{"on":"actor","do":"wave","t":1}]}]}
    (episode_root / "script.json").write_text(json.dumps(script), encoding="utf-8")
    project = ModuleType("fake_action_project")
    project.episode_ids = lambda root: ["ep-01"]
    project.load = lambda root: json.loads((Path(root) / "script.json").read_text(encoding="utf-8"))
    project.load_raw = project.load
    project.check = lambda script, root: []
    project.compile_project = lambda root: ({"shots":[]}, Path(root) / "film.json")
    project.compile_script = lambda script, root: {"schema_version":2,"fps":24,"shots":
        [{"id":s["id"],"duration":s["duration"],"actions":s.get("actions",[])} for s in script["shots"]]}
    def save(root, script, expect_revision=None):
        current = project.load_raw(root)
        if current.get("revision",0) != expect_revision:
            raise RuntimeError("stale revision")
        saved = {**script,"revision":expect_revision+1}
        (Path(root)/"script.json").write_text(json.dumps(saved),encoding="utf-8")
        return saved
    project.save = save
    adapter = NativeCelStudioAdapter(project)
    timeline = adapter.patch_episode_timeline(series_root,"ep-01",[
        {"type":"add_action","shot_id":"s1","action":{"on":"shot","do":"cam","t":0,"x":640,"y":360,"zoom":1.2}},
        {"type":"update_action","shot_id":"s1","index":0,"action":{"on":"actor","do":"wave","t":1.5}},
        {"type":"remove_action","shot_id":"s1","index":1},
    ],expected_revision=1)
    actions = timeline["shots"][0]["actions"]
    assert actions == [{"on":"actor","do":"wave","t":1.5}]
    assert timeline["revision"] == 2
    with pytest.raises(ValueError, match="action index"):
        adapter.patch_episode_timeline(series_root,"ep-01",[
            {"type":"remove_action","shot_id":"s1","index":9}
        ],expected_revision=2)


def test_native_episode_audio_media_path_is_episode_scoped_and_wav_only(tmp_path):
    series = tmp_path / "series"
    episode = series / "episodes" / "ep-01"
    (episode / "audio" / "imports").mkdir(parents=True)
    (series / "series.json").write_text('{"kind":"series","id":"series"}', encoding="utf-8")
    (episode / "script.json").write_text('{"id":"ep-01"}', encoding="utf-8")
    media = episode / "audio" / "imports" / "voice.wav"
    media.write_bytes(b"RIFF")

    project = fake_module()
    project.episode_ids = lambda root: ["ep-01"]
    adapter = NativeCelStudioAdapter(project)
    assert adapter.episode_audio_media_path(
        series, "ep-01", "audio/imports/voice.wav") == media.resolve()

    with pytest.raises(ValueError, match="inside the Episode"):
        adapter.episode_audio_media_path(series, "ep-01", "../outside.wav")
    with pytest.raises(FileNotFoundError, match="WAV"):
        (episode / "audio" / "imports" / "voice.mp3").write_bytes(b"MP3")
        adapter.episode_audio_media_path(series, "ep-01", "audio/imports/voice.mp3")


def test_native_episode_renderer_uses_shared_series_asset_root(tmp_path):
    series_root = tmp_path / "series"
    episode_root = series_root / "episodes" / "ep-01"
    episode_root.mkdir(parents=True)
    (series_root / "series.json").write_text('{"kind":"series","id":"series"}', encoding="utf-8")
    (series_root / "characters").mkdir()
    (series_root / "characters" / "luma.json").write_text("{}", encoding="utf-8")
    script = {
        "kind": "script", "schema_version": 2, "id": "ep-01", "revision": 1,
        "fps": 24, "characters": {"luma": "characters/luma.json"}, "sets": {},
        "shots": [{"id": "s1", "duration": 1.0}],
    }
    (episode_root / "script.json").write_text(json.dumps(script), encoding="utf-8")

    project = fake_module()
    project.episode_ids = lambda root: ["ep-01"]
    project.compile_script = lambda value, root: {
        "schema_version": 2, "fps": 24, "characters": {"luma": "characters/luma.json"},
        "shots": [{"id": "s1", "duration": 1.0}],
    }
    class Encoded:
        def encodeToData(self):
            return b"PNG-FRAME"
    class FakeStage:
        def __init__(self, film, root, width=None):
            assert Path(root) == series_root.resolve()
            assert width == 320
        def frame(self, shot, t, frame_index=0):
            assert shot["id"] == "s1"
            return Encoded()
    stage = ModuleType("fake_series_stage")
    stage.Stage = FakeStage
    adapter = NativeCelStudioAdapter(project, stage)
    assert adapter.render_episode_frame(series_root, "ep-01", "s1", 0.0, 320) == b"PNG-FRAME"
