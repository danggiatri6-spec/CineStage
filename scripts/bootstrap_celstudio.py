"""Provision the exact CelStudio source revision and CineStage patch overlay.

The upstream checkout stays pristine. Patches are applied to a staged copy and
published only after every patch succeeds.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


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
    """Build an isolated overlay and publish it atomically after validation."""
    if not patches:
        return upstream.resolve()

    upstream = upstream.resolve()
    output = output.expanduser().resolve()
    patch_root = patch_root.resolve()
    if output == upstream or upstream in output.parents or output in upstream.parents:
        raise SystemExit("Patched source output must be separate from the upstream checkout")
    if output.exists():
        marker_path = output / MARKER
        if not marker_path.is_file():
            raise SystemExit(f"Refusing to replace unmarked directory: {output}")
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Invalid CineStage source marker: {output}") from exc
        if marker.get("upstream_commit") != commit:
            raise SystemExit(f"Patched source belongs to a different upstream revision: {output}")

    resolved_patches: list[Path] = []
    for relative in patches:
        candidate = (patch_root / relative).resolve()
        try:
            candidate.relative_to(patch_root)
        except ValueError:
            raise SystemExit(f"Invalid or missing CelStudio patch: {relative}") from None
        if candidate == patch_root or not candidate.is_file():
            raise SystemExit(f"Invalid or missing CelStudio patch: {relative}")
        resolved_patches.append(candidate)

    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output.name}.staging-", dir=output.parent))
    backup = output.with_name(f".{output.name}.previous")
    try:
        shutil.rmtree(staging)
        shutil.copytree(
            upstream, staging,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".pytest_cache"),
        )
        # A temporary repository makes git apply reliably handle both edits and
        # newly-added files in the generated source tree. It is removed before
        # publishing, so the active runtime remains a plain source directory.
        run(["git", "init", "--quiet"], cwd=staging)
        for patch_file in resolved_patches:
            run(["git", "apply", "--check", str(patch_file)], cwd=staging)
            run(["git", "apply", str(patch_file)], cwd=staging)
        shutil.rmtree(staging / ".git")

        (staging / MARKER).write_text(
            json.dumps(
                {"upstream_commit": commit, "patches": patches},
                ensure_ascii=False, indent=2,
            ) + "\n",
            encoding="utf-8",
        )

        if backup.exists():
            raise SystemExit(f"Refusing to overwrite stale backup directory: {backup}")
        had_output = output.exists()
        if had_output:
            output.rename(backup)
        try:
            staging.rename(output)
        except Exception:
            if had_output and backup.exists():
                backup.rename(output)
            raise
        if had_output:
            shutil.rmtree(backup)
        return output
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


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
