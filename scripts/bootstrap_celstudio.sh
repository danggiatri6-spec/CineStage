#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../config/celstudio-runtime.env
source "$ROOT/config/celstudio-runtime.env"

RUNTIME_DIR="${CINESTAGE_RUNTIME_DIR:-$ROOT/.runtime/celstudio}"
PYTHON_BIN="${PYTHON:-python}"
mkdir -p "$(dirname "$RUNTIME_DIR")"

if [[ ! -d "$RUNTIME_DIR/.git" ]]; then
  git clone --filter=blob:none "$CINESTAGE_CELSTUDIO_REPOSITORY" "$RUNTIME_DIR"
fi

REMOTE="$(git -C "$RUNTIME_DIR" remote get-url origin)"
if [[ "$REMOTE" != "$CINESTAGE_CELSTUDIO_REPOSITORY" ]]; then
  echo "CelStudio checkout remote mismatch: $REMOTE" >&2
  exit 2
fi

git -C "$RUNTIME_DIR" fetch --depth 1 origin "$CINESTAGE_CELSTUDIO_COMMIT"
git -C "$RUNTIME_DIR" checkout --detach "$CINESTAGE_CELSTUDIO_COMMIT"
ACTUAL="$(git -C "$RUNTIME_DIR" rev-parse HEAD)"
if [[ "$ACTUAL" != "$CINESTAGE_CELSTUDIO_COMMIT" ]]; then
  echo "CelStudio revision mismatch: expected $CINESTAGE_CELSTUDIO_COMMIT, got $ACTUAL" >&2
  exit 3
fi

"$PYTHON_BIN" -m pip install -r "$RUNTIME_DIR/requirements.txt"
export PYTHONPATH="$RUNTIME_DIR${PYTHONPATH:+:$PYTHONPATH}"
export CINESTAGE_CELSTUDIO_SOURCE_ROOT="$RUNTIME_DIR"
export CINESTAGE_CELSTUDIO_COMMIT="$ACTUAL"

if [[ "$#" -gt 0 ]]; then
  exec "$@"
fi

echo "CelStudio pinned runtime ready at $RUNTIME_DIR ($ACTUAL)"
echo "Run commands through this script to inherit PYTHONPATH and runtime verification variables."
