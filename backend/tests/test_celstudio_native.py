from pathlib import Path
from types import ModuleType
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
    module.compile_project = lambda root: ({"id": "demo"}, Path(root) / "film.json")
    module.save = lambda root, script, expect_revision=None: {**script, "revision": 4}
    return module


def test_native_adapter_delegates_load_and_compile(project_dir):
    adapter = NativeCelStudioAdapter(fake_module())
    assert adapter.load(project_dir).script["id"] == "demo"
    result = adapter.compile(project_dir)
    assert result.film == {"id": "demo"}
    assert result.film_path == project_dir / "film.json"


def test_native_adapter_passes_expected_revision(project_dir):
    module = fake_module()
    seen = {}
    def save(root, script, expect_revision=None):
        seen["revision"] = expect_revision
        return script
    module.save = save
    NativeCelStudioAdapter(module).save(project_dir, {"id": "demo"}, expected_revision=3)
    assert seen["revision"] == 3


def test_native_adapter_rejects_incomplete_runtime():
    with pytest.raises(NativeCelStudioUnavailable):
        NativeCelStudioAdapter(ModuleType("empty"))
