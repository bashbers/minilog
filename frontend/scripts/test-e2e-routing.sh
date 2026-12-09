#!/bin/sh
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT HUP INT TERM
mkdir "$tmp_dir/bin"
: >"$tmp_dir/commands.log"

cat >"$tmp_dir/bin/node" <<'EOF'
#!/bin/sh
printf 'node %s\n' "$*" >>"$E2E_TEST_LOG"
EOF
cat >"$tmp_dir/bin/pnpm" <<'EOF'
#!/bin/sh
printf 'pnpm %s\n' "$*" >>"$E2E_TEST_LOG"
EOF
cat >"$tmp_dir/bin/google-chrome" <<'EOF'
#!/bin/sh
[ "${1:-}" = "--version" ] || exit 2
printf 'Google Chrome test-stub 1.2.3\n'
EOF
chmod +x "$tmp_dir/bin/"*

run_e2e() {
  (
    cd "$repo_root"
    env -u MINILOG_USE_RUNNER_CHROME -u E2E_FULL_MATRIX PATH="$tmp_dir/bin" E2E_TEST_LOG="$tmp_dir/commands.log" "$@" ./scripts/test-e2e.sh
  ) >"$tmp_dir/output.log" 2>&1
}

: >"$tmp_dir/commands.log"
run_e2e MINILOG_USE_RUNNER_CHROME=1
grep -q 'Google Chrome test-stub 1.2.3' "$tmp_dir/output.log"
if grep -q 'playwright install' "$tmp_dir/commands.log"; then
  echo "runner Chrome mode must not install Playwright browsers" >&2
  exit 1
fi
grep -q 'playwright test --project=mobile-chromium --project=desktop-chromium' "$tmp_dir/commands.log"

mv "$tmp_dir/bin/google-chrome" "$tmp_dir/google-chrome.stub"
if run_e2e MINILOG_USE_RUNNER_CHROME=1; then
  echo "runner Chrome mode must fail when google-chrome is missing" >&2
  exit 1
fi
grep -q 'requires google-chrome on PATH' "$tmp_dir/output.log"
mv "$tmp_dir/google-chrome.stub" "$tmp_dir/bin/google-chrome"

: >"$tmp_dir/commands.log"
run_e2e
grep -q 'playwright install chromium$' "$tmp_dir/commands.log"
grep -q 'playwright test --project=mobile-chromium --project=desktop-chromium' "$tmp_dir/commands.log"

: >"$tmp_dir/commands.log"
run_e2e E2E_FULL_MATRIX=1
grep -q 'playwright install chromium firefox webkit$' "$tmp_dir/commands.log"
grep -q 'playwright test$' "$tmp_dir/commands.log"

printf 'E2E install routing checks passed\n'
