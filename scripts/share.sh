#!/usr/bin/env bash
# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
#
# Share the running ATLAS over a temporary Cloudflare quick tunnel (https://….trycloudflare.com).
#
# It starts a SEPARATE, locked-down copy so the local development app is untouched:
#   - API on :8101 with ATLAS_ENV=staging: developer login is refused (Settings), cookies are
#     Secure, a fresh random session secret, DEMO data hidden. Sign-in is Google only, and only
#     for the allowlist; personal-use market data stays visible to operators only.
#   - Web on :3101, a production build pointed at that API (built into .next-shared).
# Same database. Ctrl-C stops all three.
#
# Google sign-in needs the printed redirect URI added to the OAuth client once per tunnel URL
# (quick-tunnel URLs change on every run; a named tunnel on your own domain keeps one URL).
#
# Usage: scripts/share.sh [--rebuild]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
API_PORT=8101
WEB_PORT=3101
LOG_DIR="$ROOT/.cache/share"
mkdir -p "$LOG_DIR"

command -v cloudflared >/dev/null || { echo "Install cloudflared first: brew install cloudflared"; exit 1; }
[ -f .env ] || { echo "No .env in $ROOT"; exit 1; }
for port in $API_PORT $WEB_PORT; do
  if lsof -tiTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use (an earlier share still running?)"; exit 1
  fi
done

pids=()
cleanup() {
  echo; echo "Stopping the shared copy…"
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT INT TERM

if [ "${1:-}" = "--rebuild" ] || [ ! -d apps/web/.next-shared ]; then
  echo "Building the shared web app (once; pass --rebuild after code changes)…"
  (cd apps/web && ATLAS_NEXT_DIST=.next-shared ATLAS_API_ORIGIN="http://localhost:$API_PORT" \
    npx next build >"$LOG_DIR/build.log" 2>&1) || { echo "Build failed: $LOG_DIR/build.log"; exit 1; }
fi

echo "Opening the tunnel…"
cloudflared tunnel --url "http://localhost:$WEB_PORT" --no-autoupdate >"$LOG_DIR/tunnel.log" 2>&1 &
pids+=($!)
URL=""
for _ in $(seq 1 60); do
  URL="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG_DIR/tunnel.log" | head -1 || true)"
  [ -n "$URL" ] && break
  sleep 1
done
[ -n "$URL" ] || { echo "No tunnel URL; see $LOG_DIR/tunnel.log"; exit 1; }

echo "Starting the shared API…"
(
  set -a; . ./.env; set +a
  export ATLAS_ENV=staging ATLAS_DEV_LOGIN=false ATLAS_PUBLIC_ORIGIN="$URL"
  ATLAS_SESSION_SECRET="$(openssl rand -hex 32)"; export ATLAS_SESSION_SECRET
  exec .venv/bin/uvicorn --factory atlas_api.main:app --port $API_PORT \
    >"$LOG_DIR/api.log" 2>&1
) &
pids+=($!)

echo "Starting the shared web app…"
(cd apps/web && ATLAS_NEXT_DIST=.next-shared ATLAS_API_ORIGIN="http://localhost:$API_PORT" exec npx next start -p $WEB_PORT >"$LOG_DIR/web.log" 2>&1) &
pids+=($!)

for _ in $(seq 1 60); do
  curl -sf "http://localhost:$WEB_PORT/api/v1/health" >/dev/null 2>&1 && break
  sleep 1
done

cat <<EOF

  ATLAS is shared at:  $URL

  Google sign-in: add this to the OAuth client's "Authorized redirect URIs"
  (console.cloud.google.com → APIs & Services → Credentials → your client):
      $URL/api/v1/auth/google/callback

  Only allowlisted Google accounts can sign in; developer login is off here.
  Logs: $LOG_DIR      Stop: Ctrl-C
EOF
wait
