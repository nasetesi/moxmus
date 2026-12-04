# MOXMUS for Android

A native Android app for your MOXMUS server. It has a native sign-in screen, and once you're signed in it shows
the server's web app in a WebView, with picture-in-picture, rotate-to-full-screen, and (from 2.0) offline downloads.

* Package `org.moxmus.app` (it was `org.movinite.app` until 2.9.8), Android 7.0+ (minSdk 24, targetSdk 34). **2.10.4** is `versionCode` 56.
* **First launch:** a welcome screen asks for your server's address (for example `https://movies.example.com`, or
  `http://192.0.2.10:8099` on your home network). **Test** checks it with the server's `/api/health`, and **Connect** saves it.
  Then the native **Sign in** screen appears.
* **Sign in:** username and password, with Show/Hide. The app calls the server's `/api/login` and passes the session
  cookie to the WebView. It never stores your password; the session cookie keeps you signed in (30 days by default on the server).
* **Change the server later:** use the gear icon at the top right of the Sign in screen. You can also long-press the logo,
  or long-press the app icon and choose **Server settings**. Plain `http://` is only allowed for the server you entered.
* **Picture in picture** (Android 8+): tap the PiP button in the player, or press Home while a film plays.
* **Rotate = full screen:** while the player is open, turning the phone sideways hides the system bars and makes the player
  full screen. Turning it upright brings the bars back.
* **2.0 — offline downloads:** people with the Viewer + Downloads role (and admins) can download films and episodes in the app.
  A **Downloads** tab replaces My List in the bottom tabs (My List stays on Home and in the account menu). Downloads run in
  the background over Wi-Fi by default, are stored encrypted, and play in the app's own player when you're offline. Unlock
  with your fingerprint, face, screen lock, or a MOXMUS PIN. Licences last 30 days and renew when the app syncs; sign-out,
  revoke, or 30 days without a sync removes the downloads. This is trust-based protection for family and friends, not
  studio-grade DRM, and the app says so.
* **2.0 — Android TV:** the app includes a Leanback launcher and a MOXMUS wordmark banner for the TV home row, plus
  WebView zoom settings (`setTextZoom(100)` on televisions only, wide viewport) so a 4K TV shows the server's 1920-wide
  layout instead of a zoomed-in page. The D-pad uses the server's TV remote navigation (1.9.1 and 1.9.2).
* **2.4 — native online player:** Play and Resume open a Media3 / ExoPlayer activity instead of the WebView's hls.js
  player. Browse stays in the WebView. The app reports real decoder, display and audio-passthrough capabilities so the
  server can Direct Play HEVC, HDR and surround when the television supports them. The on-screen controls are built for
  a D-pad and include seek-bar thumbnails, Skip Intro / Credits, Up Next, and audio / subtitle / quality menus.
  The 2.0.2 app still works against a 2.4 server (in-page player). Optional `APPLICATION_ID` (or `-PapplicationIdOverride`)
  sets a private package name for a release you already install; the public source uses `org.moxmus.app`.

## Build

    ./build-apk.sh [output-dir]      # default output: ../dist

This needs JDK 17 and the Android SDK (platform 34, build-tools 34.0.0), with `JAVA_HOME` and `ANDROID_HOME` set.

* **No signing key configured:** you get a debug-signed `moxmus-android-v<version>-debug.apk`, which is fine for trying the app.
* **Release key configured:** you get a signed `moxmus-android-v<version>.apk`.

To make a release key, see [../docs/android-signing.md](../docs/android-signing.md).
Never commit a keystore or its passwords; `.gitignore` already excludes `keystore/`, `*.jks` and `keystore.properties`.

For a new version, bump `versionCode` / `versionName` in `app/build.gradle` and `VERSION` in `BuildConfigInfo.java`.

> Android only installs an update over an existing app when both are signed with the **same key**.
> Keep your release keystore backed up.

* **2.8.0 — player-only on the phone:** like the Roku and Android TV apps, the phone app is for watching, not server administration. The Settings tab and account menu open a native **Account** screen that shows the signed-in user, the server, **App version** and **Server version** separately, Change server, Approve a TV, playback prefs (auto-skip intros and credits), Sign out, and a hook to open the future **MOXMUS Settings** app (`org.movinite.admin`, or a private package name in signed builds) when it is installed. Web Settings pages, Fix match, Scan, Artwork, Add library, and add-a-shared-server are hidden on the phone. Downloads, My List, and playback stay. The television UI is unchanged. Optional `APPLICATION_ID` still sets a private package name; the public source uses `org.moxmus.app`.
