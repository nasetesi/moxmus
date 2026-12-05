#!/usr/bin/env bash
# reset-firstrun.sh -- 2.12.2: put a MOXMUS server back to "just installed" so the browser setup wizard runs again.
#
# For a test server, or a fresh start. It does NOT touch your media files, the code, .env or the HTTPS certificate.
# What it does, in order:
#   1. stops the service
#   2. MOVES the data folder (database with every account, library, setting and watch history, thumbnails, the saved
#      email password) to  data.before-reset-<date>  next to it -- nothing is deleted, so it can be put back
#   3. starts with an empty database, makes a new one-time SETUP CODE (saved to SETUP_CODE, root-only) and starts the service
#   4. prints the code. Open the server in a browser and type it: the wizard runs from the start.
#
#     sudo bash reset-firstrun.sh          # asks you to type YES first
#     sudo bash reset-firstrun.sh --yes    # no question
#
# Put the old data back:  sudo systemctl stop media-server && sudo mv data data.new && sudo mv data.before-reset-<date> data && sudo systemctl start media-server
# Delete the old copy for good when you are sure:  sudo rm -rf data.before-reset-<date>
# Also clear the browser's saved sign-in for this address (or use a private window): the old account no longer exists.
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"
APP_NAME="media-server"; SVC_USER="media-server"; YES="no"
for a in "$@"; do case "$a" in --yes|-y) YES="yes" ;; --help|-h) awk 'NR>1 && /^#/ {sub(/^# ?/,""); print; next} NR>1 {exit}' "${BASH_SOURCE[0]}"; exit 0 ;; *) echo "Unknown option: $a (try --help)" >&2; exit 1 ;; esac; done
[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@"
[ -x .venv/bin/python ] || { echo "Not installed here (no .venv). Run install.sh first." >&2; exit 1; }
[ -d data ] || { echo "No data folder in $PROJECT_DIR. Nothing to reset." >&2; exit 1; }
RUN_AS=(); id "$SVC_USER" >/dev/null 2>&1 && RUN_AS=(runuser -u "$SVC_USER" --)
STAMP="$(date +%Y%m%d-%H%M%S)"
KEEP="data.before-reset-$STAMP"
if [ "$YES" != "yes" ]; then
  echo "This puts $PROJECT_DIR back to a just-installed state: every account, library entry, setting and watch history"
  echo "is moved to $PROJECT_DIR/$KEEP (not deleted) and the setup wizard will run again."
  echo "Your media files are not touched."
  printf "Type YES to continue: "; read -r ans
  [ "$ans" = "YES" ] || { echo "Cancelled. Nothing changed."; exit 1; }
fi
HAVE_SVC="no"; [ -d /run/systemd/system ] && systemctl cat "$APP_NAME" >/dev/null 2>&1 && HAVE_SVC="yes"
[ "$HAVE_SVC" = "yes" ] && systemctl stop "$APP_NAME"
mv data "$KEEP"
mkdir -p data/thumbs data/transcode data/prefetch data/subs data/offline
# the server's own HTTPS certificate and local certificate authority are kept (browsers and apps that trusted it keep working)
if [ -d "$KEEP/secrets/tls" ]; then mkdir -p data/secrets && chmod 700 data/secrets && cp -a "$KEEP/secrets/tls" data/secrets/tls; fi
id "$SVC_USER" >/dev/null 2>&1 && { chown -R "$SVC_USER":"$SVC_USER" data; chmod 750 data; }
rm -f ADMIN_PASSWORD SETUP_CODE
OUT="$("${RUN_AS[@]}" .venv/bin/python -m app.cli init 2>&1)" || { echo "$OUT"; echo "FAILED: could not start a fresh database. Your data is in $KEEP" >&2; exit 1; }
CODE="$(echo "$OUT" | sed -n 's/^SETUP_CODE=//p' | head -n1)"
if [ -n "$CODE" ]; then
  ( umask 077; printf 'MOXMUS first-run setup code -- %s\nsetup code: %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$CODE" > SETUP_CODE )
  chmod 600 SETUP_CODE
fi
[ "$HAVE_SVC" = "yes" ] && systemctl start "$APP_NAME"
echo ""
echo "Reset done. The old data is in $PROJECT_DIR/$KEEP"
if [ -n "$CODE" ]; then echo "Setup code: $CODE"; echo "Open this server in a browser (a private window is simplest) and type the code."; fi
