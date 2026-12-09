#!/usr/bin/env python3
"""Bootstrap pinned CelStudio and run the authenticated local PC MVP API."""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series-id", required=True, help="Path-safe logical ID for the local CelStudio Series")
    parser.add_argument("--series-root", required=True, type=Path, help="Existing directory containing series.json")
    args = parser.parse_args()

    if sys.version_info < (3, 11):
        print("Python 3.11 or newer is required.", file=sys.stderr)
        return 2
    missing_tools = [name for name in ("git", "ffmpeg", "ffprobe") if shutil.which(name) is None]
    if missing_tools:
        print("Required command-line tools missing from PATH: " + ", ".join(missing_tools), file=sys.stderr)
        return 2
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.series_id):
        print("Series ID must contain only letters, digits, underscore or hyphen.", file=sys.stderr)
        return 2

    series_root = args.series_root.expanduser().resolve()
    if not series_root.is_dir() or not (series_root / "series.json").is_file():
        print(f"Not a CelStudio Series directory: {series_root}", file=sys.stderr)
        return 2

    missing = [name for name in ("fastapi", "pydantic", "uvicorn") if importlib.util.find_spec(name) is None]
    if missing:
        print("Missing CineStage backend dependencies: " + ", ".join(missing), file=sys.stderr)
        print(f'Install them with: "{sys.executable}" -m pip install -e "{ROOT / "backend"}"', file=sys.stderr)
        return 2

    bootstrap = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "bootstrap_celstudio.py")],
        cwd=ROOT, text=True, capture_output=True,
    )
    if bootstrap.stdout:
        print(bootstrap.stdout, end="")
    if bootstrap.returncode:
        if bootstrap.stderr:
            print(bootstrap.stderr, file=sys.stderr, end="")
        return bootstrap.returncode

    active_source = None
    for line in bootstrap.stdout.splitlines():
        if line.startswith("CelStudio active source: "):
            active_source = line.partition(": ")[2].strip()
            break
    if not active_source or not Path(active_source).is_dir():
        print("Bootstrap did not return a verified active CelStudio source directory.", file=sys.stderr)
        return 3

    token = os.environ.get("CINESTAGE_LOCAL_ACCESS_TOKEN") or secrets.token_urlsafe(32)
    if len(token) < 32:
        print("CINESTAGE_LOCAL_ACCESS_TOKEN must contain at least 32 characters.", file=sys.stderr)
        return 2

    env = os.environ.copy()
    python_paths = [str(ROOT / "backend" / "src"), active_source]
    if env.get("PYTHONPATH"):
        python_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_paths)
    env["CINESTAGE_LOCAL_SERIES_ID"] = args.series_id
    env["CINESTAGE_LOCAL_SERIES_ROOT"] = str(series_root)
    env["CINESTAGE_LOCAL_ACCESS_TOKEN"] = token

    print("\nCineStage local PC runtime is configured.")
    print("API: http://127.0.0.1:8000")
    print("Series ID: " + args.series_id)
    print("Bearer token (paste into the Studio Access token field):")
    print(token)
    print("\nThe API is loopback-only. Keep this terminal open; Ctrl+C stops the runtime.")
    try:
        return subprocess.call([sys.executable, "-m", "cinestage.director.api"], cwd=ROOT, env=env)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
