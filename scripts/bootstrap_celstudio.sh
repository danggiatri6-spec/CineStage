#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_DIR="${CINESTAGE_RUNTIME_DIR:-$ROOT/.runtime/celstudio}"
PATCHED_DIR="${CINESTAGE_CELSTUDIO_PATCHED_DIR:-${RUNTIME_DIR}-cinestage}"
PYTHON_BIN="${PYTHON:-python}"

mkdir -p "$(dirname "$RUNTIME_DIR")"
BOOTSTRAP_OUTPUT="$("$PYTHON_BIN" "$ROOT/scripts/bootstrap_celstudio.py" \
  --checkout-dir "$RUNTIME_DIR" \
  --patched-dir "$PATCHED_DIR")"
printf '%s\n' "$BOOTSTRAP_OUTPUT"

ACTIVE_SOURCE="$(printf '%s\n' "$BOOTSTRAP_OUTPUT" | sed -n 's/^CelStudio active source: //p')"
UPSTREAM_SOURCE="$(printf '%s\n' "$BOOTSTRAP_OUTPUT" | sed -n 's/^CelStudio upstream source: //p')"
ACTUAL_COMMIT="$(printf '%s\n' "$BOOTSTRAP_OUTPUT" | sed -n 's/^CelStudio upstream revision: //p')"
if [[ -z "$ACTIVE_SOURCE" || -z "$UPSTREAM_SOURCE" || -z "$ACTUAL_COMMIT" ]]; then
  echo "CelStudio bootstrap did not report verified source paths and commit" >&2
  exit 4
fi

export PYTHONPATH="$ACTIVE_SOURCE${PYTHONPATH:+:$PYTHONPATH}"
export CINESTAGE_CELSTUDIO_SOURCE_ROOT="$ACTIVE_SOURCE"
export CINESTAGE_CELSTUDIO_UPSTREAM_ROOT="$UPSTREAM_SOURCE"
export CINESTAGE_CELSTUDIO_COMMIT="$ACTUAL_COMMIT"

if [[ "$#" -gt 0 ]]; then
  exec "$@"
fi

echo "CelStudio patched runtime ready at $ACTIVE_SOURCE ($ACTUAL_COMMIT)"
