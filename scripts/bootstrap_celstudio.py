"""Provision the exact CelStudio source revision and CineStage patch overlay.

The upstream checkout stays pristine. CineStage patches are applied to a
separate generated source tree so upstream provenance and local enhancements
remain independently inspectable.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "backend" / "cinestage-runtime" / "celstudio.lock.json"
DEFAULT_DIR = Path.home() / ".cache" / "cinestage" / "celstudio"
MARKER = ".cinestage-source.json"


def run(command: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(
        command, cwd=cwd, check=True, text=True, capture_output=True
    )
    return result.stdout.strip()


def prepare_patched_source(
    upstream: Path, output: Path, patch_root: Path, patches: list[str], commit: str
) -> Path:
    """Build an isolated, repeatable overlay without modifying upstream source."""
    if not patches:
        return upstream

    upstream = upstream.resolve()
    output = output.expanduser().resolve()
    patch_root = patch_root.resolve()
    if output == upstream or upstream in output.parents or output in upstream.parents:
        raise SystemExit("Patched source output must be separate from the upstream checkout")

    if output.exists():
        marker_path = output / MARKER
        if not marker_path.is_file():
            raise SystemExit(f"Refusing to replace unmarked directory: {output}")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if marker.get("upstream_commit") != commit:
            raise SystemExit(f"Patched source belongs to a different upstream revision: {output}")
        shutil.rmtree(output)

    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        upstream, output,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".pytest_cache"),
    )

    for relative in patches:
        patch_file = (patch_root / relative).resolve()
        if patch_root not in patch_file.parents or not patch_file.is_file():
            raise SystemExit(f"Invalid or missing CelStudio patch: {relative}")
        run(["git", "apply", "--no-index", "--check", str(patch_file)], cwd=output)
        run(["git", "apply", "--no-index", str(patch_file)], cwd=output)

    (output / MARKER).write_text(
        json.dumps(
            {"upstream_commit": commit, "patches": patches},
            ensure_ascii=False, indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout-dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument(
        "--patched-dir", type=Path,
        help="Generated patched source directory (defaults beside --checkout-dir)",
    )
    parser.add_argument("--no-install", action="store_true",
                        help="Only checkout/verify source; do not install upstream requirements")
    args = parser.parse_args()

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    repository = lock["repository"]
    commit = lock["commit"]
    patches = lock.get("patches", [])
    if not isinstance(patches, list) or any(not isinstance(item, str) for item in patches):
        raise SystemExit("CelStudio lock patches must be a list of relative patch paths")

    checkout = args.checkout_dir.expanduser().resolve()
    if checkout.exists():
        if not (checkout / ".git").is_dir():
            raise SystemExit(f"Refusing to reuse non-git directory: {checkout}")
        origin = run(["git", "remote", "get-url", "origin"], cwd=checkout)
        if origin.rstrip("/").removesuffix(".git") != repository.rstrip("/").removesuffix(".git"):
            raise SystemExit(f"Checkout origin mismatch: {origin}")
        dirty = run(["git", "status", "--porcelain"], cwd=checkout)
        if dirty:
            raise SystemExit(f"Refusing to overwrite a dirty CelStudio checkout: {checkout}")
    else:
        checkout.parent.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--no-checkout", repository, str(checkout)])

    run(["git", "fetch", "--depth", "1", "origin", commit], cwd=checkout)
    run(["git", "checkout", "--detach", "--force", commit], cwd=checkout)
    actual = run(["git", "rev-parse", "HEAD"], cwd=checkout)
    if actual != commit:
        raise SystemExit(f"CelStudio revision mismatch: expected {commit}, got {actual}")

    source = prepare_patched_source(
        checkout,
        args.patched_dir or checkout.parent / f"{checkout.name}-cinestage",
        LOCK.parent / "patches",
        patches,
        commit,
    )
    requirements = checkout / lock["runtime_requirements"]
    if not requirements.is_file():
        raise SystemExit(f"Pinned CelStudio requirements file is missing: {requirements}")
    if not args.no_install:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", str(requirements)],
            check=True,
        )

    print(f"CelStudio upstream revision: {actual}")
    print(f"CelStudio upstream source: {checkout}")
    print(f"CelStudio active source: {source}")
    print(f"Set PYTHONPATH={source}{os.pathsep}$PYTHONPATH")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
