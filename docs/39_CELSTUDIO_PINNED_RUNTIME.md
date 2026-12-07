# CelStudio pinned runtime and smoke test

## Why source checkout is required

The pinned upstream revision `ebda4deae5753768e5b42136981799b6fcdbf466` does not provide a Python package build configuration. Its installation guide prescribes a source checkout, `pip install -r requirements.txt`, and `PYTHONPATH` pointing at the checkout. CineStage therefore pins the upstream Git commit rather than declaring a nonexistent package dependency.

The machine-readable pin is `backend/cinestage-runtime/celstudio.lock.json`. The upstream MIT notice is recorded there; retain the upstream LICENSE whenever source is vendored.

## Provision

From the CineStage repository root:

```bash
python scripts/bootstrap_celstudio.py
```

The script clones or verifies the exact commit, refuses a dirty or unrelated existing checkout, checks out the pinned SHA detached, and installs upstream runtime requirements. To use a custom location:

```bash
python scripts/bootstrap_celstudio.py --checkout-dir /path/to/CartoonAI
```

For offline/reproducible CI steps where dependencies are installed separately, use `--no-install`.

Expose the checkout to CineStage's Python process:

- Linux/macOS: `export PYTHONPATH="/path/to/CartoonAI:$PYTHONPATH"`
- PowerShell: `$env:PYTHONPATH = "C:\path\to\CartoonAI;$env:PYTHONPATH"`

The backend's native adapter imports `celstudio.v2.project` and `celstudio.v2.stage` from this source tree. The adapter does not translate CelStudio's script or film schema.

## Real upstream smoke test

Set `CINESTAGE_CELSTUDIO_ROOT` to the pinned checkout root and run:

```bash
PYTHONPATH="/path/to/CartoonAI:backend/src" CINESTAGE_CELSTUDIO_ROOT="/path/to/CartoonAI" \
  python -m pytest backend/tests/test_celstudio_upstream_smoke.py -q
```

The test verifies the checked-out Git SHA, loads the complete `projects/taller-v3` fixture, validates and compiles it, then renders a real frame through the native Stage and checks the PNG signature. It copies the project to a temporary directory before compilation because CelStudio writes the derived `film.json` alongside the script.

This smoke test is intentionally distinct from mock-based adapter unit tests. CI must provision the pinned checkout and run this test in a dedicated integration job before native runtime integration can be called certified.
