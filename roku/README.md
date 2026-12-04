# MOXMUS for Roku

A sideloadable Roku channel for your own [Movinite](../README.md) server. Version **1.0**
(`AppVersion()` 1.0.0, `manifest` 1.0.00000). It is the source of the 0.1.47 build, numbered 1.0
for its first publication.

The current channel in this folder is **1.0.38** (`AppVersion()` 1.0.38, manifest `build_version` 00038). The first public source release was 1.0.0.

**Status: sideloaded through Developer Mode; it is not in the Roku Channel Store.** See [Known issues](#known-issues).

![Sign-in with a phone code and a QR code](docs/roku-login-code-qr.png)

## What it does

- **Sign in by phone code:** the TV shows a code and a QR code; approve it on a phone that is signed in to your server.
  A password form is there too. The channel never stores your password; it keeps a session token on the Roku and does not log it.
- **Home, Libraries, Search** (an on-screen keyboard), a **details page** with Play and Mark watched, resume and progress.
- **Playback:** HLS transcode, or Direct Play of MP4 when the Roku can decode it, with a 12-second watchdog that falls back to a transcode.
  Text captions (WebVTT), and burned-in captions for picture subtitles (PGS / VobSub). A purple loading ring while it starts.
- **Photos** (server 2.11.0 or later): Albums and Timeline, a full-screen viewer and a slideshow, and short clips. On an older server the Photos screen shows "not available".
- The first screen asks for your server's address, for example `https://movies.example.com` or `http://192.0.2.10:8099` on your home network.

| Details | Search | Starting a stream |
|---|---|---|
| ![Details page](docs/roku-details.png) | ![Search](docs/roku-search.png) | ![Starting direct play](docs/roku-player-start.png) |

*These images are preview renders at 1920×1080, not captures from a Roku. Titles such as Harbor Light are made up.*

## Needs

- A MOXMUS server, **2.6.4 or newer** (it must return the session token in `/api/login` and `/api/pair/poll`, and accept it as a header
  or `ms_session` query). 2.6.8 or newer is recommended. Server 2.7.0 is not required.
- A Roku with Developer Mode on. The channel is laid out for 1920×1080 (`ui_resolutions=fhd`).
- To build it: Python 3 and Node.js with `npm`.

## Build

From this folder:

    npm install
    python3 scripts/build.py

The build first runs a BrightScript reserved-word check (`scripts/check-brightscript.py`), then `brighterscript`, and writes
`out/movinite-roku-<version>.zip` plus a `.sha256` file only if both pass. The zip is not committed to this repository.

## Sideload

1. On the Roku, turn on Developer Mode: press Home 3 times, Up 2 times, Right, Left, Right, Left, Right, then set a developer password and
   note the Roku's address on your network. Use your own password; it is only ever typed on the Roku and on the page below.
2. In a browser on the same network open `http://<ROKU-IP>/` (for example `http://192.0.2.50/`). Sign in as `rokudev` with
   `<YOUR-DEV-PASSWORD>`.
3. Choose **Upload**, pick `out/movinite-roku-<version>.zip`, and choose **Install**. The channel opens on the Roku.
4. On the first screen choose **Change address**, type your server's address, and press **Connect**. Then sign in with the phone code.

Do not publish a Roku developer password, a signing key or a packaged `.pkg` in this repository.

## Known issues

- **Not confirmed fully working.** It signs in, loads Home, and plays on more than one Roku, but boot timing and the HUD chips still want a human check on more panels.
- **Remux is off.** Remux delivery of HEVC (`RemuxEnabled()` in `source/utils.brs`) is disabled: with server 2.6.8 the playlist request
  still failed quickly, so the channel transcodes instead. Do not turn it back on without a title that plays end to end through remux.
- **Direct Play can stall on a slow single connection.** Direct Play sends the original bitrate over one connection; if three stalls happen in
  the first 90 seconds the channel switches to a transcode.
- **No password-reset screen yet.** Forgot password (server 2.7.0) is on the web and phone app; on the Roku use the phone code, or ask your admin.
- No store listing is included. The channel is sideload only.

See [CHANGELOG.md](CHANGELOG.md) for the history from 0.1 to 1.0.
