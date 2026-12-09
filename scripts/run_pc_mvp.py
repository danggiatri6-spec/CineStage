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
import signal
import time
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


def ensure_series_root(
    series_root: Path, series_id: str, series_title: str, *,
    create: bool, project_module=None,
) -> Path:
    """Validate an existing Series or create a new one through native CelStudio."""
    root = series_root.expanduser().resolve()
    if not create:
        if not root.is_dir() or not (root / "series.json").is_file():
            raise ValueError(f"Not a CelStudio Series directory: {root}")
        return root

    if root.name != series_id:
        raise ValueError("For --create-series, the --series-root folder name must equal --series-id")
    if root.exists():
        raise FileExistsError(f"Refusing to overwrite existing Series path: {root}")
    if project_module is None:
        from celstudio.v2 import project as project_module
    root.parent.mkdir(parents=True, exist_ok=True)
    created = Path(project_module.create_series(root.parent, series_id, series_title or series_id)).resolve()
    if created != root or not (created / "series.json").is_file():
        raise RuntimeError("CelStudio did not create the expected Series directory")
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series-id", required=True, help="Path-safe logical ID for the local CelStudio Series")
    parser.add_argument("--series-root", required=True, type=Path, help="Existing Series directory, or new <workspace>/<series-id> path with --create-series")
    parser.add_argument("--create-series", action="store_true", help="Create a new native CelStudio Series at --series-root")
    parser.add_argument("--series-title", default="", help="Display title used only with --create-series")
    args = parser.parse_args()

    if sys.version_info < (3, 11):
        print("Python 3.11 or newer is required.", file=sys.stderr)
        return 2
    missing_tools = [name for name in ("git", "ffmpeg", "ffprobe", "node", "npm") if shutil.which(name) is None]
    if missing_tools:
        print("Required command-line tools missing from PATH: " + ", ".join(missing_tools), file=sys.stderr)
        return 2
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.series_id):
        print("Series ID must contain only letters, digits, underscore or hyphen.", file=sys.stderr)
        return 2

    series_root = args.series_root.expanduser().resolve()
    if args.create_series:
        if series_root.name != args.series_id or series_root.exists():
            print("For --create-series, --series-root must be a new folder whose name equals --series-id.", file=sys.stderr)
            return 2
    elif not series_root.is_dir() or not (series_root / "series.json").is_file():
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

    if args.create_series:
        sys.path.insert(0, active_source)
    try:
        series_root = ensure_series_root(
            series_root, args.series_id, args.series_title,
            create=args.create_series,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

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

    frontend_root = ROOT / "frontend"
    if not (frontend_root / "node_modules" / "vite").is_dir():
        print("Installing Studio frontend dependencies...")
        npm_path = shutil.which("npm")
        install_command = f'"{npm_path}" install' if os.name == "nt" else [npm_path, "install"]
        install = subprocess.run(
            install_command, cwd=frontend_root, env=env, shell=(os.name == "nt"),
        )
        if install.returncode:
            return install.returncode

    def spawn(command, *, cwd, shell=False):
        return subprocess.Popen(
            command, cwd=cwd, env=env, shell=shell,
            creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0),
            start_new_session=(os.name != "nt"),
        )

    def stop_process(process):
        if process is None or process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True, check=False,
            )
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True, check=False,
                )
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait(timeout=10)

    def wait_for_http(url, process, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Service exited before becoming ready: {url}")
            try:
                with urlopen(url, timeout=2) as response:
                    if response.status == 200:
                        return
            except (OSError, URLError):
                time.sleep(0.5)
        raise RuntimeError(f"Service did not become ready within {timeout} seconds: {url}")

    api_process = None
    studio_process = None
    npm_path = shutil.which("npm")
    studio_command = (
        f'"{npm_path}" run dev -- --host 127.0.0.1 --strictPort --port 5173'
        if os.name == "nt"
        else [npm_path, "run", "dev", "--", "--host", "127.0.0.1", "--strictPort", "--port", "5173"]
    )
    try:
        api_process = spawn(
            [sys.executable, "-m", "cinestage.director.api"], cwd=ROOT,
        )
        wait_for_http("http://127.0.0.1:8000/health", api_process)
        studio_process = spawn(
            studio_command, cwd=frontend_root, shell=(os.name == "nt"),
        )
        wait_for_http("http://127.0.0.1:5173/", studio_process)
        print("\nCineStage local PC Studio is ready.")
        print("Studio: http://127.0.0.1:5173")
        print("API:    http://127.0.0.1:8000")
        print("Series ID: " + args.series_id)
        print("Bearer token (paste into the Studio Access token field):")
        print(token)
        print("\nBoth services are loopback-only. Keep this terminal open; Ctrl+C stops both.")
        while api_process.poll() is None and studio_process.poll() is None:
            time.sleep(0.5)
        return api_process.returncode or studio_process.returncode or 1
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Could not start CineStage Studio: {exc}", file=sys.stderr)
        return 3
    finally:
        stop_process(studio_process)
        stop_process(api_process)


if __name__ == "__main__":
    raise SystemExit(main())
