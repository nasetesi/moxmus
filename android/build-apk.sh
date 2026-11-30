#!/usr/bin/env bash
# build-apk.sh -- build and sign the Movinite Android app.
#   ./build-apk.sh [output-dir]      (default output: the folder above this one)
# Needs JDK 17 and the Android SDK (platform 34, build-tools 34.0.0):
#   JAVA_HOME / ANDROID_HOME from the environment, else the box defaults below.
#
# Signing:
#   * With a release key (keystore/keystore.properties, KEYSTORE_PROPS=/path, or the
#     MOVINITE_KEYSTORE_FILE / MOVINITE_KEYSTORE_PASSWORD / MOVINITE_KEY_ALIAS /
#     MOVINITE_KEY_PASSWORD environment variables) it builds a signed release APK:
#     movinite-android-v<version>.apk
#   * Without one it builds a debug-signed APK: movinite-android-v<version>-debug.apk
# Always sign updates with the SAME key, otherwise Android refuses to install them
# over the installed app. Never commit the keystore or its passwords.
# Optional: APPLICATION_ID overrides applicationId for a privately packaged APK.
# Leave unset for org.movinite.app.
set -euo pipefail
cd "$(dirname "$0")"
HERE="$PWD"
export JAVA_HOME="${JAVA_HOME:-/workspace/tools/jdk-17.0.21.1+2}"
export ANDROID_HOME="${ANDROID_HOME:-/workspace/tools/android-sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export PATH="$JAVA_HOME/bin:$PATH"
BT="$ANDROID_HOME/build-tools/34.0.0"
OUT="${1:-$HERE/..}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
[ -x "$JAVA_HOME/bin/java" ] || { echo "JDK 17 not found (set JAVA_HOME)"; exit 1; }
[ -d "$BT" ] || { echo "Android build-tools 34.0.0 not found (set ANDROID_HOME)"; exit 1; }
[ -z "${KEYSTORE_PROPS:-}" ] && [ -f "$HERE/keystore/keystore.properties" ] && export KEYSTORE_PROPS="$HERE/keystore/keystore.properties"
echo "sdk.dir=$ANDROID_HOME" > local.properties
V="$(sed -n "s/^ *versionName '\(.*\)'/\1/p" app/build.gradle)"
grep -q "VERSION = \"$V\"" app/src/main/java/org/movinite/app/BuildConfigInfo.java || { echo "BuildConfigInfo.VERSION must match versionName $V"; exit 1; }
chmod +x gradlew 2>/dev/null || true
GRADLE_ARGS=(--no-daemon -q clean)
if [ -n "${APPLICATION_ID:-}" ]; then
  GRADLE_ARGS+=("-PapplicationIdOverride=$APPLICATION_ID")
fi
if [ -n "${KEYSTORE_PROPS:-}" ] || [ -n "${MOVINITE_KEYSTORE_FILE:-}" ]; then
  GRADLE_ARGS+=(assembleRelease)
  if [ -n "${KEYSTORE_PROPS:-}" ]; then
    GRADLE_ARGS+=("-PkeystoreProps=$KEYSTORE_PROPS")
  fi
  bash ./gradlew "${GRADLE_ARGS[@]}"
  APK="app/build/outputs/apk/release/app-release.apk"
  DEST="$OUT/movinite-android-v$V.apk"
  [ -f "$APK" ] || { echo "no signed APK produced -- check the signing settings"; exit 1; }
else
  echo "No release key configured -> building a debug-signed APK (see docs/android-signing.md)."
  GRADLE_ARGS+=(assembleDebug)
  bash ./gradlew "${GRADLE_ARGS[@]}"
  APK="app/build/outputs/apk/debug/app-debug.apk"
  DEST="$OUT/movinite-android-v$V-debug.apk"
  [ -f "$APK" ] || { echo "no APK produced"; exit 1; }
fi
"$BT/apksigner" verify --print-certs "$APK" | grep -E "Signer #1 certificate (DN|SHA-256)" || { echo "apksigner verify FAILED"; exit 1; }
cp "$APK" "$DEST"
( cd "$OUT" && sha256sum "$(basename "$DEST")" > "$(basename "$DEST").sha256" )
echo "$DEST"; cat "$DEST.sha256"
