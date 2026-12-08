#!/usr/bin/env bash
set -euo pipefail

image_file=${1:?usage: smoke_images.sh published-images.tsv}
project="minilog-publish-${GITHUB_RUN_ID:-local}"
tmpdir=$(mktemp -d)
started=0
success=0

cleanup() {
  status=$?
  if [ "$success" -ne 1 ]; then
    docker compose -p "$project" -f docker-compose.images.yml logs --no-color || true
  fi
  if [ "$started" -eq 1 ]; then
    docker compose -p "$project" -f docker-compose.images.yml down --volumes --remove-orphans || true
  fi
  rm -rf "$tmpdir"
  exit "$status"
}
trap cleanup EXIT

frontend_image=''
backend_image=''
while IFS=$'\t' read -r name image digest; do
  [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "Invalid digest for $name" >&2; exit 1; }
  case "$name:$image" in
    frontend:docker.io/scraplab/minilog-frontend) frontend_image="$image@$digest" ;;
    backend:docker.io/scraplab/minilog-backend) backend_image="$image@$digest" ;;
    *) echo "Unexpected published image record: $name $image" >&2; exit 1 ;;
  esac
done < "$image_file"
[ -n "$frontend_image" ] && [ -n "$backend_image" ] || { echo 'Both digest-pinned images are required' >&2; exit 1; }
export MINILOG_FRONTEND_IMAGE="$frontend_image" MINILOG_BACKEND_IMAGE="$backend_image"
export MINILOG_PORT=8080 MINILOG_PUBLIC_ORIGIN=http://localhost:8080 MINILOG_SETUP_TOKEN=
if [ -n "${GITHUB_ENV:-}" ]; then
  printf 'MINILOG_FRONTEND_IMAGE=%s\nMINILOG_BACKEND_IMAGE=%s\n' \
    "$MINILOG_FRONTEND_IMAGE" "$MINILOG_BACKEND_IMAGE" >> "$GITHUB_ENV"
fi

compose=(docker compose -p "$project" -f docker-compose.images.yml)
"${compose[@]}" config --format json > "$tmpdir/compose.json"
python3 - "$tmpdir/compose.json" "$frontend_image" "$backend_image" <<'PY'
import json, sys
config = json.load(open(sys.argv[1], encoding="utf-8"))
assert set(config["services"]) == {"api", "web"}
assert config["services"]["web"]["image"] == sys.argv[2]
assert config["services"]["api"]["image"] == sys.argv[3]
assert all("build" not in service for service in config["services"].values())
assert config["services"]["api"]["expose"] == ["8000"]
assert config["volumes"]["minilog-data"]
PY
started=1
"${compose[@]}" up --detach --pull always
timeout 120s bash -c '
  until api=$(docker compose -p "$1" -f docker-compose.images.yml ps -q api) &&
    web=$(docker compose -p "$1" -f docker-compose.images.yml ps -q web) &&
    [ -n "$api" ] && [ -n "$web" ] &&
    [ "$(docker inspect --format="{{.State.Health.Status}}" "$api")" = healthy ] &&
    [ "$(docker inspect --format="{{.State.Health.Status}}" "$web")" = healthy ]; do sleep 2; done
' _ "$project"
frontend/scripts/compose-smoke.sh
success=1
