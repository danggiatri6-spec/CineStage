"""Provision the exact CelStudio source revision used by CineStage.

The upstream repository is not a pip-installable distribution. This script
checks out its pinned source tree and installs the upstream runtime requirements.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "backend" / "cinestage-runtime" / "celstudio.lock.json"
DEFAULT_DIR = Path.home() / ".cache" / "cinestage" / "celstudio"


def run(command: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(
        command, cwd=cwd, check=True, text=True, capture_output=True
    )
    return result.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout-dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--no-install", action="store_true",
                        help="Only checkout/verify source; do not install upstream requirements")
    args = parser.parse_args()

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    repository = lock["repository"]
    commit = lock["commit"]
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

    requirements = checkout / lock["runtime_requirements"]
    if not requirements.is_file():
        raise SystemExit(f"Pinned CelStudio requirements file is missing: {requirements}")
    if not args.no_install:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", str(requirements)],
            check=True,
        )

    print(f"CelStudio revision: {actual}")
    print(f"CelStudio source: {checkout}")
    print(f"Set PYTHONPATH={checkout}{os.pathsep}$PYTHONPATH")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
