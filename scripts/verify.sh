#!/usr/bin/env bash
# Run the same full release checks as GitHub Actions before pushing.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -z "${PLAYWRIGHT_MODULE:-}" && -d /tmp/workanywhere-browser-check/node_modules/playwright ]]; then
  export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
fi
if [[ -z "${NODE_PATH:-}" && -d /tmp/workanywhere-browser-check/node_modules ]]; then
  export NODE_PATH=/tmp/workanywhere-browser-check/node_modules
fi
# Local caches can hold several Chromium revisions, and the one Playwright's
# executablePath() expects may not be downloaded. Pick the newest installed one;
# GitHub Actions installs the exact revision instead.
if [[ -z "${CHROME_PATH:-}" ]]; then
  candidate=$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux*/chrome 2>/dev/null | sort -V | tail -1 || true)
  if [[ -n "$candidate" && -x "$candidate" ]]; then export CHROME_PATH="$candidate"; fi
fi

connect_python=""
for candidate in .venv-connect/bin/python /tmp/wa-connect-venv/bin/python; do
  if [[ -x "$candidate" ]]; then connect_python="$candidate"; break; fi
done

suite="${VERIFY_SUITE:-all}"
output="${TMPDIR:-/tmp}/wa-verify-$(date +%Y%m%d-%H%M%S)-$$"
args=(--suite "$suite" --jobs "${VERIFY_JOBS:-4}" --output "$output")
if [[ -n "$connect_python" ]]; then args+=(--connect-python "$connect_python"); fi
python3 scripts/check_release.py "${args[@]}" "$@"
