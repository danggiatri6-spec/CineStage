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
