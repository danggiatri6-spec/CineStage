#!/usr/bin/env python3
"""Cross-platform smoke test for the first-run local PC MVP launcher."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8000"
STUDIO_URL = "http://127.0.0.1:5173/"


def request_json(path: str, *, token: str, method: str = "GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        BASE_URL + path,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    with urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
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


def main() -> int:
    token = secrets.token_urlsafe(40)
    with tempfile.TemporaryDirectory(prefix="cinestage-pc-smoke-") as temp:
        temp_root = Path(temp)
        series_root = temp_root / "ci-series"
        log_path = temp_root / "launcher.log"
        env = os.environ.copy()
        env["CINESTAGE_LOCAL_ACCESS_TOKEN"] = token
        command = [
            sys.executable, str(ROOT / "scripts" / "run_pc_mvp.py"),
            "--series-id", "ci-series",
            "--series-root", str(series_root),
            "--create-series",
            "--series-title", "CineStage CI Series",
        ]
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                creationflags=creationflags, start_new_session=(os.name != "nt"),
            )
            try:
                ready = False
                deadline = time.monotonic() + 600
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        break
                    try:
                        with urlopen(BASE_URL + "/health", timeout=3) as response:
                            if response.status == 200:
                                ready = True
                                break
                    except (OSError, URLError):
                        time.sleep(2)
                if not ready:
                    raise RuntimeError("local API did not become healthy within 10 minutes")

                studio_ready = False
                studio_deadline = time.monotonic() + 120
                while time.monotonic() < studio_deadline:
                    if process.poll() is not None:
                        break
                    try:
                        with urlopen(STUDIO_URL, timeout=3) as response:
                            html = response.read(4096).decode("utf-8", errors="replace")
                            if response.status == 200 and "<html" in html.lower():
                                studio_ready = True
                                break
                    except (OSError, URLError):
                        time.sleep(1)
                if not studio_ready:
                    raise RuntimeError("Director Studio frontend did not become ready at http://127.0.0.1:5173")

                created = request_json(
                    "/api/v1/celstudio/series/ci-series/episodes",
                    token=token, method="POST",
                    payload={"episode_id": "ci-episode", "title": "CI Episode"},
                )
                if created.get("script", {}).get("id") != "ci-episode":
                    raise RuntimeError("Episode creation returned an unexpected native script")

                listing = request_json(
                    "/api/v1/celstudio/series/ci-series/episodes", token=token,
                )
                episodes = listing.get("episodes", [])
                if not any(item.get("id") == "ci-episode" for item in episodes):
                    raise RuntimeError("Created Episode was not returned by the Series listing")

                print("PASS: pinned CelStudio bootstrap, local API + Studio startup, auth, Series creation, and Episode CRUD")
                return 0
            except Exception:
                log.flush()
                print(log_path.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
                raise
            finally:
                stop_process(process)
        # The launcher log is retained in the temporary directory until this scope exits.
        if process.returncode not in (0, 130):
            print(log_path.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"PC MVP startup smoke failed: {exc}", file=sys.stderr)
        raise
