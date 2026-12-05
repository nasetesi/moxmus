#!/usr/bin/env bash
# setup-code.sh -- 2.12.1: show the first-run setup code (the one the setup wizard in the browser asks for).
# It only exists while the server has no accounts yet.
#     sudo bash setup-code.sh          # show the current code
#     sudo bash setup-code.sh --new    # make a new code (the old one and any half-finished claim stop working)
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"
[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@"
[ -x .venv/bin/python ] || { echo "Not installed here (no .venv). Run install.sh first." >&2; exit 1; }
RUN_AS=(); id media-server >/dev/null 2>&1 && RUN_AS=(runuser -u media-server --)
OUT="$("${RUN_AS[@]}" .venv/bin/python -m app.cli setup-code ${1:+"$1"})"
CODE="$(echo "$OUT" | sed -n 's/^SETUP_CODE=//p')"
if [ -n "$CODE" ]; then
  ( umask 077; printf 'MOXMUS first-run setup code -- %s\nsetup code: %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$CODE" > "$PROJECT_DIR/SETUP_CODE" )
  chmod 600 "$PROJECT_DIR/SETUP_CODE"
  echo "Setup code: $CODE"
  echo "Open this server in a browser and type it. It stops working once the administrator account exists."
else
  echo "$OUT" | grep -v '^ADMIN_STATUS=' || true
  rm -f "$PROJECT_DIR/SETUP_CODE"
fi
