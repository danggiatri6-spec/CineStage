# 41 · Pinned CelStudio Runtime Bootstrap and CI

## Pin and patch overlay

CineStage consumes CelStudio as a source checkout, not as a guessed PyPI package or VCS dependency. The upstream repository and exact commit are locked in `backend/cinestage-runtime/celstudio.lock.json`.

The bootstrap creates two separate directories:
- an untouched upstream checkout at the exact pinned commit;
- an isolated CineStage overlay with all three patches applied in lock-file order.

The upstream checkout remains pristine. The active Python import path points to the patched overlay. The overlay marker records the upstream commit and exact patch list.

## Local setup

Run:

```bash
bash scripts/bootstrap_celstudio.sh
```

To run the real native integration test:

```bash
CINESTAGE_RUNTIME_DIR="$PWD/.runtime/celstudio" \
CINESTAGE_CELSTUDIO_PROJECT_ROOT="$PWD/.runtime/celstudio/projects/taller-v3" \
  bash scripts/bootstrap_celstudio.sh python -m pytest backend/tests/test_celstudio_runtime_integration.py -q
```

The integration gate verifies the upstream Git commit, the overlay marker and patch order, imports CelStudio from the patched overlay, loads and validates the real upstream project, compiles it, and renders a PNG frame through the native Stage renderer.

On Linux, install Skia runtime libraries (`libegl1`, `libgl1`, and `libgles2`) before rendering. CI provisions them explicitly.

## Runtime safety

- Never silently accept a different upstream revision.
- Never treat an arbitrary installed CelStudio distribution as proof of compatibility.
- Never import from the pristine checkout when the lock requires patched modules.
- Do not claim native runtime CI is green until the workflow completes successfully.
