#!/bin/sh
set -eu

if [ "${MINILOG_USE_RUNNER_CHROME:-0}" = 1 ]; then
  if ! command -v google-chrome >/dev/null 2>&1; then
    echo "MINILOG_USE_RUNNER_CHROME=1 requires google-chrome on PATH" >&2
    exit 1
  fi
  google-chrome --version
fi

node scripts/e2e-port.mjs
pnpm build

if [ "${1:-}" = "--" ]; then
  shift
fi

if [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then
  cache_root=${XDG_CACHE_HOME:-${HOME:?HOME must be set to locate the Playwright browser cache}/.cache}
  export PLAYWRIGHT_BROWSERS_PATH="$cache_root/ms-playwright"
fi

if [ "${MINILOG_USE_RUNNER_CHROME:-0}" = 1 ]; then
  exec pnpm exec playwright test --project=mobile-chromium --project=desktop-chromium "$@"
elif [ "${E2E_FULL_MATRIX:-0}" = 1 ]; then
  pnpm exec playwright install chromium firefox webkit
  exec pnpm exec playwright test "$@"
else
  pnpm exec playwright install chromium
  exec pnpm exec playwright test --project=mobile-chromium --project=desktop-chromium "$@"
fi
