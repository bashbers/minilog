#!/bin/sh
set -eu

origin=${1:-http://localhost:8080}

curl -fsS "$origin/api/v1/health/live" >/dev/null
curl -fsS "$origin/api/v1/health/ready" >/dev/null
headers=$(curl -fsSI "$origin/")
printf '%s' "$headers" | grep -qi '^Content-Security-Policy:'
printf '%s' "$headers" | grep -qi '^Permissions-Policy:'
printf '%s' "$headers" | grep -qi '^X-Content-Type-Options: nosniff'

missing_icon_status=$(curl -sS -o /dev/null -w '%{http_code}' "$origin/icon.png")
if [ "$missing_icon_status" != 404 ]; then
  echo "unexpected missing icon.png status: $missing_icon_status" >&2
  exit 1
fi

for asset in icon.svg icon-192.png icon-512.png apple-touch-icon.png; do
  content_type=$(curl -fsSI "$origin/$asset" | tr -d '\r' | awk 'tolower($1) == "content-type:" { print tolower($2) }')
  case "$asset:$content_type" in
    icon.svg:image/svg+xml|*.png:image/png) ;;
    *)
      echo "unexpected content type for $asset: $content_type" >&2
      exit 1
      ;;
  esac
done

status=$(
  head -c 2097152 /dev/zero |
    curl -sS -o /dev/null -w '%{http_code}' -X POST \
      -H 'Content-Type: application/octet-stream' --data-binary @- \
      "$origin/api/v1/imports/piyolog/preview"
)
if [ "$status" != 401 ]; then
  echo "unexpected upload proxy status: $status" >&2
  exit 1
fi

echo "Compose health, headers, icon assets, and upload proxy checks passed."
