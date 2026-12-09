from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "bootstrap_celstudio.py"
SPEC = importlib.util.spec_from_file_location("bootstrap_celstudio", SCRIPT)
BOOTSTRAP = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(BOOTSTRAP)


def test_patched_source_overlay_keeps_upstream_pristine_and_is_repeatable(tmp_path):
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
    output = tmp_path / "generated" / "celstudio"
    patches = ["0001-native-enhancement.patch"]

    result = BOOTSTRAP.prepare_patched_source(
        upstream, output, patch_root, patches, "pinned-commit"
    )
    assert result == output.resolve()
    assert (upstream / "module.py").read_text(encoding="utf-8") == "value = 'upstream'\n"
    assert (output / "module.py").read_text(encoding="utf-8") == "value = 'enhanced'\n"

    # A second bootstrap rebuilds from pristine source rather than double-applying.
    BOOTSTRAP.prepare_patched_source(upstream, output, patch_root, patches, "pinned-commit")
    assert (output / "module.py").read_text(encoding="utf-8") == "value = 'enhanced'\n"


def test_patched_source_refuses_to_replace_unmarked_directory(tmp_path):
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    (output / "user-data.txt").write_text("keep", encoding="utf-8")
    patch_root = tmp_path / "patches"
    patch_root.mkdir()

    with pytest.raises(SystemExit, match="unmarked directory"):
        BOOTSTRAP.prepare_patched_source(
            upstream, output, patch_root, ["missing.patch"], "pinned-commit"
        )
    assert (output / "user-data.txt").read_text(encoding="utf-8") == "keep"


def test_patch_paths_cannot_escape_patch_root(tmp_path):
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    patch_root = tmp_path / "patches"
    patch_root.mkdir()
    outside = tmp_path / "outside.patch"
    outside.write_text("not a patch", encoding="utf-8")

    with pytest.raises(SystemExit, match="Invalid or missing"):
        BOOTSTRAP.prepare_patched_source(
            upstream, tmp_path / "output", patch_root, ["../outside.patch"], "pinned-commit"
        )
