from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "bootstrap_celstudio.py"
SPEC = importlib.util.spec_from_file_location("bootstrap_celstudio", SCRIPT)
BOOTSTRAP = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(BOOTSTRAP)


def make_patch_tree(tmp_path: Path):
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    (upstream / "module.py").write_text("value = 'upstream'\n", encoding="utf-8")
    patch_root = tmp_path / "patches"
    patch_root.mkdir()
    patch = patch_root / "0001-native-enhancement.patch"
    patch.write_text(
        "--- a/module.py\n"
        "+++ b/module.py\n"
        "@@ -1 +1 @@\n"
        "-value = 'upstream'\n"
        "+value = 'enhanced'\n",
        encoding="utf-8",
    )
    return upstream, patch_root, patch


def test_overlay_is_pristine_repeatable_and_records_patch_set(tmp_path):
    upstream, patch_root, _ = make_patch_tree(tmp_path)
    output = tmp_path / "generated" / "celstudio"
    patches = ["0001-native-enhancement.patch"]

    result = BOOTSTRAP.prepare_patched_source(upstream, output, patch_root, patches, "pinned")
    assert result == output.resolve()
    assert (upstream / "module.py").read_text(encoding="utf-8") == "value = 'upstream'\n"
    assert (output / "module.py").read_text(encoding="utf-8") == "value = 'enhanced'\n"
    assert json.loads((output / BOOTSTRAP.MARKER).read_text())["patches"] == patches

    BOOTSTRAP.prepare_patched_source(upstream, output, patch_root, patches, "pinned")
    assert (output / "module.py").read_text(encoding="utf-8") == "value = 'enhanced'\n"


def test_overlay_rebuilds_when_patch_set_changes(tmp_path):
    upstream, patch_root, _ = make_patch_tree(tmp_path)
    output = tmp_path / "output"
    BOOTSTRAP.prepare_patched_source(
        upstream, output, patch_root, ["0001-native-enhancement.patch"], "pinned"
    )
    second = patch_root / "0002-second.patch"
    second.write_text(
        "--- a/module.py\n+++ b/module.py\n@@ -1 +1 @@\n"
        "-value = 'enhanced'\n+value = 'second'\n",
        encoding="utf-8",
    )
    BOOTSTRAP.prepare_patched_source(
        upstream, output, patch_root,
        ["0001-native-enhancement.patch", "0002-second.patch"], "pinned"
    )
    marker = json.loads((output / BOOTSTRAP.MARKER).read_text())
    assert marker["patches"] == ["0001-native-enhancement.patch", "0002-second.patch"]
    assert (output / "module.py").read_text(encoding="utf-8") == "value = 'second'\n"


def test_failed_patch_keeps_previous_overlay_intact(tmp_path):
    upstream, patch_root, _ = make_patch_tree(tmp_path)
    output = tmp_path / "output"
    BOOTSTRAP.prepare_patched_source(
        upstream, output, patch_root, ["0001-native-enhancement.patch"], "pinned"
    )
    broken = patch_root / "broken.patch"
    broken.write_text("not a patch\n", encoding="utf-8")

    with pytest.raises(Exception):
        BOOTSTRAP.prepare_patched_source(
            upstream, output, patch_root,
            ["0001-native-enhancement.patch", "broken.patch"], "pinned"
        )
    assert (output / "module.py").read_text(encoding="utf-8") == "value = 'enhanced'\n"


def test_refuses_to_replace_unmarked_directory(tmp_path):
    upstream, patch_root, _ = make_patch_tree(tmp_path)
    output = tmp_path / "output"
    output.mkdir()
    (output / "user-data.txt").write_text("keep", encoding="utf-8")

    with pytest.raises(SystemExit, match="unmarked directory"):
        BOOTSTRAP.prepare_patched_source(
            upstream, output, patch_root, ["missing.patch"], "pinned"
        )
    assert (output / "user-data.txt").read_text(encoding="utf-8") == "keep"


def test_patch_paths_and_symlinks_cannot_escape_patch_root(tmp_path):
    upstream, patch_root, _ = make_patch_tree(tmp_path)
    outside = tmp_path / "outside.patch"
    outside.write_text("not a patch", encoding="utf-8")
    (patch_root / "escape.patch").symlink_to(outside)

    for relative in ("../outside.patch", "escape.patch"):
        with pytest.raises(SystemExit, match="Invalid or missing"):
            BOOTSTRAP.prepare_patched_source(
                upstream, tmp_path / f"output-{relative.replace('/', '-')}",
                patch_root, [relative], "pinned"
            )


def test_overlay_applies_new_files_and_removes_temporary_git_metadata(tmp_path):
    upstream, patch_root, _ = make_patch_tree(tmp_path)
    patch = patch_root / "0002-add-module.patch"
    patch.write_text(
        "diff --git a/new_module.py b/new_module.py\\n"
        "new file mode 100644\\n"
        "--- /dev/null\\n"
        "+++ b/new_module.py\\n"
        "@@ -0,0 +1,2 @@\\n"
        "+def answer():\\n"
        "+    return 42\\n",
        encoding="utf-8",
    )
    output = tmp_path / "output"
    BOOTSTRAP.prepare_patched_source(
        upstream, output, patch_root, ["0002-add-module.patch"], "pinned"
    )
    assert (output / "new_module.py").read_text(encoding="utf-8") == (
        "def answer():\\n    return 42\\n"
    )
    assert not (output / ".git").exists()
