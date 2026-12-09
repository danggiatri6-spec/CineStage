# 41 · Pinned CelStudio Runtime Bootstrap and CI

## Pin

CineStage consumes CelStudio as a source checkout, not as a guessed PyPI package or PEP 508 VCS dependency. The upstream repository does not publish Python packaging metadata. The authoritative URL and exact commit live in `config/celstudio-runtime.env`.

The pin currently targets `scorpile/CartoonAI@ebda4deae5753768e5b42136981799b6fcdbf466`. Update the pin only after re-auditing the upstream API signatures and running the native integration gate.

## Local setup

Run:

```bash
bash scripts/bootstrap_celstudio.sh
```

The script clones or updates `.runtime/celstudio`, checks the configured remote, checks out the exact commit detached, verifies the resulting SHA, installs the upstream-declared requirements, and prepares `PYTHONPATH` for commands passed to the script.

To run the real runtime smoke test:

```bash
CINESTAGE_CELSTUDIO_PROJECT_ROOT=/absolute/path/to/a/real/celstudio/project \
  bash scripts/bootstrap_celstudio.sh python -m pytest backend/tests/test_celstudio_runtime_integration.py
```

The real fixture must include its complete character, set, prop and image assets. Do not use a hand-written minimal script as a substitute for a renderer fixture. On Linux, install the Skia runtime libraries (`libegl1`, `libgl1` and `libgles2`) before importing CelStudio; the CI workflow provisions these explicitly.

## CI gate

The dedicated GitHub Actions workflow provisions the pinned upstream checkout and runs a real fixture through native load, validation, compilation and PNG frame rendering. The default fixture is the upstream `projects/taller-v3` project.

This gate is deliberately separate from the fast unit suite because Skia and native media dependencies add installation and runtime cost. It does not call paid AI providers.

## Runtime safety

- Never silently accept a different upstream revision.
- Never import an arbitrary installed `celstudio` distribution as proof of compatibility.
- Keep the source checkout and project roots explicitly configured.
- Keep generated `film.json` and other runtime outputs out of source-control commits.
- Do not claim native runtime CI is green until the workflow has actually completed successfully.
