#!/usr/bin/env python3
"""Read-only PC MVP environment preflight; performs no installs or file mutations."""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(name: str, ok: bool, detail: str, *, required: bool = True) -> tuple[str, bool, str, bool]:
    return name, ok, detail, required


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series-root", type=Path, help="Optional existing CelStudio Series directory")
    args = parser.parse_args()

    results: list[tuple[str, bool, str, bool]] = []
    results.append(check("Python >= 3.11", sys.version_info >= (3, 11), sys.version.split()[0]))
    for executable in ("git", "ffmpeg", "ffprobe", "node", "npm"):
        resolved = shutil.which(executable)
        results.append(check(executable, resolved is not None, resolved or "not found on PATH"))

    backend_project = ROOT / "backend" / "pyproject.toml"
    lock_path = ROOT / "backend" / "cinestage-runtime" / "celstudio.lock.json"
    results.append(check("Backend project", backend_project.is_file(), str(backend_project.relative_to(ROOT))))
    results.append(check("CelStudio runtime lock", lock_path.is_file(), str(lock_path.relative_to(ROOT))))

    if lock_path.is_file():
        try:
            lock = json.loads(lock_path.read_text(encoding="utf-8"))
            patches = lock.get("patches", [])
            valid = isinstance(patches, list) and bool(lock.get("commit"))
            missing = [str(item) for item in patches if not (ROOT / "backend" / "cinestage-runtime" / "patches" / item).is_file()]
            results.append(check("Pinned runtime patches", valid and not missing,
                                 "all locked patches present" if not missing else "missing: " + ", ".join(missing)))
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            results.append(check("Pinned runtime patches", False, f"invalid lock: {exc}"))

    for module in ("fastapi", "pydantic", "skia"):
        present = importlib.util.find_spec(module) is not None
        results.append(check(f"Python module: {module}", present,
                             "available" if present else "not installed",
                             required=module != "skia"))

    if args.series_root is not None:
        root = args.series_root.expanduser().resolve()
        valid = root.is_dir() and (root / "series.json").is_file()
        results.append(check("CelStudio Series root", valid,
                             str(root) if valid else "directory or series.json missing"))

    failed_required = 0
    for name, ok, detail, required in results:
        state = "PASS" if ok else ("FAIL" if required else "OPTIONAL")
        print(f"[{state}] {name}: {detail}")
        if not ok and required:
            failed_required += 1

    print(f"\nPC preflight: {len(results) - failed_required}/{len(results)} checks passed; "
          f"{failed_required} required issue(s).")
    return 1 if failed_required else 0


if __name__ == "__main__":
    raise SystemExit(main())
