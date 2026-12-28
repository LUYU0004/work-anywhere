#!/usr/bin/env bash
# Run the same release checks as GitHub Actions before pushing.
set -euo pipefail
cd "$(dirname "$0")/.."

suite="${VERIFY_SUITE:-all}"
jobs="${VERIFY_JOBS:-4}"
retry="${VERIFY_RETRY:-1}"
output="${VERIFY_OUTPUT:-${TMPDIR:-/tmp}/wa-verify-$(date +%Y%m%d-%H%M%S)-$$}"

die() { echo "verify: $*" >&2; exit 2; }

command -v python3 >/dev/null 2>&1 || die "需要 Python 3"

if [[ "$suite" == "browser" || "$suite" == "all" ]]; then
  command -v node >/dev/null 2>&1 || die "浏览器检查需要 Node.js"
  if [[ -z "${PLAYWRIGHT_MODULE:-}" && -d /tmp/workanywhere-browser-check/node_modules/playwright ]]; then
    export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
  fi
  if [[ -z "${NODE_PATH:-}" && -d /tmp/workanywhere-browser-check/node_modules ]]; then
    export NODE_PATH=/tmp/workanywhere-browser-check/node_modules
  fi
  expected=$(node -e "process.stdout.write(require(process.env.PLAYWRIGHT_MODULE||'playwright').chromium.executablePath())" 2>/dev/null || true)
  [[ -n "$expected" ]] || die "找不到 Playwright 模块；请设置 PLAYWRIGHT_MODULE 和 NODE_PATH，或运行 npm install --prefix /tmp/workanywhere-browser-check playwright"
  if [[ -z "${CHROME_PATH:-}" ]]; then
    if [[ -x "$expected" ]]; then
      export CHROME_PATH="$expected"
    else
      # Local caches can hold several Chromium revisions, and the one Playwright's
      # executablePath() expects may not be downloaded. Pick the newest installed one;
      # GitHub Actions installs the exact revision instead.
      candidate=$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux*/chrome 2>/dev/null | sort -V | tail -1 || true)
      if [[ -n "$candidate" && -x "$candidate" ]]; then
        export CHROME_PATH="$candidate"
      else
        die "找不到 Chromium；请运行 playwright install chromium 或设置 CHROME_PATH"
      fi
    fi
  fi
fi

if [[ "$suite" == "integration" || "$suite" == "all" ]]; then
  command -v docker >/dev/null 2>&1 || die "集成检查需要 Docker"
  docker info >/dev/null 2>&1 || die "Docker 守护进程不可用"
  command -v openssl >/dev/null 2>&1 || die "集成检查需要 openssl"
fi

connect_python=""
if [[ "$suite" != "browser" ]]; then
  if [[ -n "${VERIFY_CONNECT_PYTHON:-}" ]]; then
    [[ -x "$VERIFY_CONNECT_PYTHON" ]] || die "VERIFY_CONNECT_PYTHON 不可执行：$VERIFY_CONNECT_PYTHON"
    connect_python="$VERIFY_CONNECT_PYTHON"
  else
    for candidate in .venv-connect/bin/python /tmp/wa-connect-venv/bin/python; do
      if [[ -x "$candidate" ]]; then connect_python="$candidate"; break; fi
    done
    if [[ -z "$connect_python" ]] && python3 -c 'import aiohttp, argon2, websockets' >/dev/null 2>&1; then
      connect_python=python3
    fi
  fi
  if [[ -z "$connect_python" ]]; then
    die "找不到带 Connect 依赖的 Python。请创建虚拟环境：
  python3 -m venv .venv-connect
  .venv-connect/bin/python -m pip install -r services/connect/requirements.txt
或设置 VERIFY_CONNECT_PYTHON。"
  fi
fi

args=(--suite "$suite" --jobs "$jobs" --retry "$retry" --output "$output")
if [[ -n "$connect_python" ]]; then args+=(--connect-python "$connect_python"); fi
echo "verify: suite=$suite jobs=$jobs retry=$retry output=$output" >&2
python3 scripts/check_release.py "${args[@]}" "$@"
