# MOXMUS Settings

Phone companion for administering a MOXMUS server: first-run administrator, users and invites,
libraries, scans, sharing, transcoding and the other server settings.

## Package names

- Public builds use `org.moxmus.admin` (the default `applicationId`).
- A private build can set a different `applicationId` with `-PapplicationIdOverride=...` or the
  `APPLICATION_ID` environment variable, so it keeps updating an existing private install.
  The Java/Kotlin namespace stays `org.movinite.admin`.

Version 1.0.6 is `versionCode` 7.

## Build

```
export JAVA_HOME=/path/to/jdk-17
export ANDROID_HOME=/path/to/android-sdk
./build-apk.sh ../dist
```

Signing uses `KEYSTORE_PROPS` or the same `MOVINITE_KEYSTORE_*` environment variables as the Android
player. Without a key the script builds a debug-signed APK. Never commit a keystore or its passwords.

## Player hand-off

The Android player opens Settings with the action `org.movinite.admin.OPEN` and reads the device id
through the signature permission `org.movinite.admin.READ_DEVICE_ID`. Those contract names are
independent of the package id. The player currently looks for two older Settings package ids only, so
it does not yet find `org.moxmus.admin`. A later player change is needed before the password-less
hand-off finds the public Settings app.
