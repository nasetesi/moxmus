# MOXMUS for Roku: channel changelog

Sideloaded channel, built from this folder. Server releases live in the repository's
top-level `CHANGELOG.md`.

## 1.0.38 (manifest 1.0.00038, `AppVersion()` 1.0.38) -- 2026-12-03
Photos for photo libraries (server 2.11.0 or later): Albums and Timeline tabs, a Slideshow button, a paged grid, a full-screen viewer and a slideshow with the remote. Clips play in a Video node. Back closes the viewer or goes up a folder before leaving Photos. Photo libraries skip the generic cover request, and counts say "items". On an older server the screen shows "not available".

The default server address in this tree is the placeholder `https://movies.example.com` (or `http://192.0.2.10:8099` on a LAN).

## 1.0.5 (manifest 1.0.00005, `AppVersion()` 1.0.5) -- 2026-11-30
New name and logo: the channel is now **MOXMUS** (Movie and Music Sharing). Channel title, on-screen text, home-screen icons, splash screen and in-app logo are new. The registry section, the `X-Movinite-Session` header and the User-Agent keep their old names, so sign-in and saved settings carry over. Zip name is now `moxmus-roku-<version>.zip`.

## 1.0.4 (manifest 1.0.00004, `AppVersion()` 1.0.4) -- 2026-11-29
Current channel source. Builds on the 1.0.0 public tree. Numbered 1.0.4 to match
the installed channel and to keep the third version number at or below .10; this
source also includes later caption and hero fixes from private sideloads that had
been numbered 1.0.5–1.0.20. Setup still uses the placeholder
`https://movies.example.com` (or `http://192.0.2.10:8099` on a LAN).

- **1.0.1–1.0.2:** Play from start is not overwritten by saved progress; mid-title
  HLS captions use `offset_ms` from the HLS start; player image assets are
  packaged; hero titles wrap onto at most two lines; slimmer left icon rail.
- **1.0.3:** Never set `SubtitleConfig` on HLS (that caused a black screen). Text
  captions are drawn by an in-app WebVTT overlay in title time.
- **1.0.4:** Caption first letters, a centered nav rail, and a dark Settings
  screen (a missing 9-patch had been showing as a blue panel).
- **1.0.5–1.0.20:** Cue-tag parsing, retry while a subtitle track is still being
  prepared, tighter cue timing from the Video node, an English-first captions
  list, and hero layout fixes so the title and Play button stay clear of the
  synopsis.

## 1.0 (manifest 1.0, `AppVersion()` 1.0.0): first public source release
This is the source of the 0.1.47 build (manifest `build_version` 00057), numbered 1.0 for
the first publication of the channel. Behavior is the same as 0.1.47, plus two changes for
a public repository:

- **No built-in server address.** The setup screen no longer defaults to the author's own
  server. It shows the placeholder `https://movies.example.com`; choose **Change address** and type
  your server's address, for example `https://movies.example.com` or `http://192.0.2.10:8099`.
- **Version numbers** are `1.0.0` in `AppVersion()` (Settings screen and the
  `Movinite-Roku/<version>` user agent), `package.json` and `bsconfig.json`, and
  `major_version=1`, `minor_version=0`, `build_version=00000` in `manifest`.

Status: the channel runs on three Roku TVs on a home network (sign-in by phone code, Home,
Libraries, Search, details, HLS playback, captions). It has not been reviewed beyond that.
Remux is off, and some things still need a human check on more panels (see the README).

The history below is from 0.1 up to 0.1.47 (the zip name; the manifest `build_version` is in
brackets).

## 0.1.47 (00057) — Direct Play falls back when the connection cannot sustain it
User report: Direct Play struggles (it was in use on the Roku before remux was turned
off). Measured the path to the server from this network:

| | throughput |
|---|---|
| single connection | **~1.1 MB/s = 8.7 Mbit/s** (TTFB 220ms) |
| six parallel connections | 5.3 MB/s = **42 Mbit/s** |

So the limit is **per connection**, not the link. Direct Play (and remux) ship the
ORIGINAL bitrate down a single connection; a 1080p rip is often well above 9 Mbit/s,
which shows up exactly as reported — the picture starts, then stalls every few
seconds. A transcode is bitrate-capped and segmented, so it holds up.

- **New: mid-playback stall detection.** The 12s start watchdog only ever covered the
  *first picture*; once playing, nothing watched the stream. `noteStall()` now counts
  re-buffers after playback has started, and at **three inside the first 90s** of a
  direct or remux stream it switches to transcoding at the current position, with a
  toast. Three is enough to ride out one hiccup and few enough to act before the
  viewer gives up.
- Stall count and clock reset on every `startMode()`, and the switch reuses the
  existing deferred `restartStream()` so the Video node is genuinely idle first.
- If the transcode then fails, `fallback()` reports it rather than looping back to the
  mode that just stalled.

Note this is adaptive rather than a change of preference: Direct Play is still tried
first, since it is free and perfect when the bitrate fits.

## 0.1.46 (00056) — one continuous logo instead of three loading screens
Asked for: keep the main logo up and load the home screen behind it.

Before, a cold start showed **three** different logos in a row: Roku's splash, then
the scene's own boot overlay (logo at 520x160, centred at y=460), then — because
`startApp()` hid the overlay immediately and the empty home screen put up its own
full-screen "Loading your home..." scrim — a third logo at 352x110 with a spinner.

- **The boot overlay is now the splash image itself**, full screen, so the handover
  from Roku's splash to the scene's first frame is pixel-identical. Measured the
  splash: its artwork sits at y 320-726, centred on x 959 — nothing like where the old
  overlay drew its logo, which is what made the jump visible.
- **The overlay stays up while the home screen builds behind it.** `HomeScreen` raises
  a new `ready` field once rows, hero and focus are all in place; `MainScene` observes
  it and fades the splash out over 0.4s onto an already-drawn home screen.
- **The busy scrim is suppressed while the splash is up** — during boot the splash *is*
  the loading state.
- The "Loading your home..." text appears only if the boot passes **2.5s**, so a normal
  start reads as one uninterrupted splash with no text flash.
- **It cannot stick on the logo.** `ready` is raised on the failure paths too (including
  401), and a 15s guard timer reveals the screen regardless. Measured on the guest TV:
  revealed after **1465-1576ms** on the real signal, never the guard — in fact home is
  ready slightly *before* Roku lifts its own splash (`splash_min_time=1600`).

Also removed the dead `year` assignment in `DetailsScreen.paintShow`. **Correction to
the 0.1.42 note**, which claimed this was already done: that change deleted only the
`year = ""` initialiser and left the assignment, so the compile warning kept appearing
on every launch until now.

## 0.1.45 (00053) — remux off again
Server 2.6.8 fixed the HEVC playlist, so 0.1.44 turned remux back on. It still fails:
the playlist request errors in about **half a second** — too fast for ffmpeg to have
started, so something upstream of the muxer is still wrong. Off again at the user's
call. `RemuxEnabled()` is false; the delivery chain is direct -> transcode.

The fast failure is at least cheap now: the fallback to transcoding costs no real wait,
where the original symptom was a 12s stall before it gave up.

Do not flip this back to true without a title that demonstrably plays through remux
end to end.

## 0.1.44 (00052) — remux re-enabled against server 2.6.8
Server 2.6.8 shipped the HEVC remux playlist fix, so `RemuxEnabled()` went true. Kept
for the record; superseded by 0.1.45 the same evening when remux still failed.

## 0.1.43 (00051) — remux delivery disabled
The server advertises `playback.remux` on plenty of titles (The Mongoose among them),
but the remux stream never produces a first picture. Every attempt burned the 12s
start watchdog and then fell back to transcoding, so the viewer waited twice for one
play. Reported by the user: a title badged **Remux ready** shows
*"Switching to transcoding (no picture yet)"*.

- New `RemuxEnabled()` in `utils.brs`, returning **false**. It gates the mode in
  `startBest()` and in `fallback()`, so the chain is now direct -> transcode.
- The **Remux ready** badge on the details page is gated by the same flag — it was
  promising a delivery path the player would never take.
- Nothing was deleted: `startMode("remux")` and its URL builder are intact. Flip the
  flag to `true` once the server side works.

Server-side follow-up needed on `/api/items/<id>/hls/remux/index.m3u8` — the channel
cannot tell whether the playlist, the segments or the audio repackaging is at fault,
and this laptop has no route to the server to probe it.

## 0.1.42 (00050) — fix: the HUD chips could not be activated
- **The Video node was eating OK.** `PlayerVideo.onKeyEvent` returned `false` for
  everything except `*`, which hands the key to the **base Video node** — and the base
  implements OK / play / pause / left / right as its own transport. With
  `enableUI=false` that UI is not even drawn, so those presses did nothing visible and
  never reached `PlayerScreen`. It did not matter while captions and quality sat on
  bare Up and Down (0.1.40 and earlier), because the base ignores those; 0.1.41 moved
  both behind **OK on a chip**, so they became unreachable.
- `PlayerVideo` now re-raises every key the screen implements on a new `screenKey`
  field and returns `true`, so the base Video node sees none of them. `back` and the
  rest stay the platform's business.
- `PlayerScreen.onKeyEvent`'s body became `handleKey(key)`, shared by real key events
  (the pickers' LabelList bubbles them up) and by keys relayed from the video.
- HUD auto-hide **4s -> 6s**: reaching a chip takes an Up and then an OK, and the
  second press is only honoured while the HUD is still up.
- Dropped an unused `year` local in `DetailsScreen.paintShow`. (Only half of it: the
  assignment survived and the warning persisted until 0.1.46.)

Verified: compiles clean, no runtime warnings, player opens and `back` routes through
`handleKey`. **The chip presses themselves are not script-verifiable** — ECP accepts
`Select`/`Up` with a 200 but the device never delivers them to a channel once the
player screen is up (only `back` gets through), so this needs a human press.

## 0.1.41 (00046) — player HUD rebuilt (option C), transparent throughout
- **Transparent HUD.** The hard-edged `0x000000CC` slab is replaced by a gradient
  scrim peaking at **0.72**, so the picture stays visible behind the controls.
- **Real transport controls** instead of a line of key hints: -10 / play-pause / +10,
  centred, with the play glyph swapping to pause with the actual state.
- **Scrubber with a knob** that tracks position, elapsed on the left and **remaining**
  on the right.
- **Captions and Quality chips** on screen, plus a meta line under the title showing
  the profile and whether it is Direct Play, Remux or Transcoding.
- **Transparent pickers.** The captions and quality panels go `0x171B24FF` ->
  `0x171B24D2` with the full-screen backdrop `0x000000D0` -> `0x0A0C1066`.

### Key model
Up moves to the chip row, Down returns to the transport row; Left/Right pick a chip
there and OK opens it, while on the transport row they still seek and OK pauses.

The chips are **plain Posters painted from `m.hudZone` / `m.chipIdx`**, not focusable
nodes. That was deliberate: every lockup today came from SceneGraph focus (RowList
swallowing keys, a hidden-but-attached button keeping focus), and an index needs no
focus chain. `onHudHide()` resets the zone so the next press always starts predictably.

- New assets in `images/player/`: play, pause, back10, fwd10, knob, hud-scrim.
- Removed the now-unused `hudHint` label and its stale `ApplyFont` reference.

## 0.1.40 (00044) — fix-up on the loading ring
- `bufferingBarOpacity` / `retrievingBarOpacity` are **not** `Video` fields. Setting
  them logged `Tried to set nonexistent field "bufferingbaropacity" of a
  "PlayerVideo" node` every time the player opened, and did nothing — so the stock
  bars were not actually being hidden by those lines. `enableUI = false` (already
  set) is what suppresses them. The real fields are `bufferingBar` / `retrievingBar`,
  which take a *node* to draw instead of the default.
- Caught on one Roku; another set did not log it because that run never
  opened the player.
- `AppVersion()` -> 0.1.40.

## 0.1.39 (00043) — playback loading ring

Replaces the stock Video buffering bar and the "Buffering..." / BusySpinner
wait overlay with a centered Movinite-purple ring, matching the 2.6.6 phone
and TV web player.

- Hide `bufferingBar` / `retrievingBar` (opacity 0, `enableUI` already false).
- Determinate fill is the max of `Video.bufferingStatus.percentage` and
  `ready/need` from `GET /api/items/{id}/play-start` (2.6.6, read-only).
  Poll every 0.5 s through an `HttpTask` with the same cookie / Bearer /
  `X-Movinite-Session` auth the channel already uses. The fill is floored to
  a 5% step so a lower value is never drawn as a higher one.
- When neither signal is known, a 280° arc spins (`scaleRotateCenter` on a
  Poster). No percentage is invented or shown as text.
- The ring hides only when the Video state is `playing` and the position
  has advanced, not on `playing` alone. Mid-play rebuffers show the same
  ring with an empty label and no scrim.
- Status label keeps short messages such as "Starting...", "Switching...",
  and "Still preparing this title...". It never says "Buffering".
- `AppVersion()` is now 0.1.39. It had been left at 0.1.8 through 0.1.38,
  so Settings and the User-Agent were stale; `build.py` also reads this
  string for the zip name.

## 0.1.38 (00042) — the loading screen
- **The hero rendered empty.** `<Group id="hero">` was visible from the start with
  blank labels, so the loading screen showed a stray focused "Play" button sitting
  over nothing. It is now hidden until `updateHero()` has a real item (and on the
  "no titles" path, where Play is the only control).
- **Loading overlay rebuilt.** It was a 60%-black scrim with one line of text at
  y=520, which let a half-built screen show through. Now opaque `0x0F1115F2` with the
  Movinite logo, a spinner and the message stacked and centred.
- Logo drawn at 352x110 to match the asset's true 3.2 aspect (640x200) rather than
  stretching it to 3.27.
- The Home Play button, the loading and boot labels and the toast were still on
  Roku's system fonts; all moved to the bundled NotoSans.

## 0.1.37 (00040) — hide "Transcode up to <profile>"
- Removed from the Details playback line. It exposed an internal delivery decision
  and, now that the player has a quality picker on Up, it was both redundant and the
  thing most likely to look wrong after a caps change.
- "Direct Play", "Remux ready" and the HDR label still show.
- `BestProfile()` is left in `utils.brs`, unused, with a note: the descending-order
  trap it guards against had already bitten three separate call sites.

## 0.1.36 (00039) — in-player restarts hung; caption switches no longer re-encode
Reported as: changing captions or quality sat on "Buffering" then "Still preparing
this title", and only backing out and resuming recovered it.

- **Root cause: the Video node was re-armed in the same tick as `stop`.**
  `restartStream()` called `m.video.control = "stop"` and `playUrl()` then assigned
  new content and called `play` immediately. The node is still tearing the previous
  stream down at that point and quietly ignores both. A fresh play worked because it
  built a new node — which is exactly why backing out and resuming recovered it.
  Restarts now clear `content`, then run through a 0.4 s timer so the node is idle
  before it is re-armed.
- **Text caption switches no longer kill the transcode.** Changing a text track only
  alters `content.SubtitleConfig`; the HLS URL is identical. The old code still called
  `stopTranscode()`, forcing the server into a cold re-encode from the seek point —
  the bulk of that long wait. `restartStream()` takes a `keepSession` flag, true for
  text-subtitle changes, false for quality and burn-in where the encode genuinely
  changes.
- Wait text now reads "Switching..." during the handover.

## 0.1.35 (00038) — "No picture yet" on the first play of a transcode
- The start watchdog was a flat **12 s**. A cold transcode has to spin up ffmpeg and
  encode from the seek point before any segment is playable, which takes longer than
  that — so the first attempt was torn down, "No picture yet" appeared, and the
  automatic retry then succeeded because the segments existed by then. Reported on the
  one Roku as "second try works"; the log showed the same
  `play mode=transcode pos=507` twice.
- Watchdog is now per mode: **12 s** for direct play and remux (which start almost
  immediately), **30 s** for a transcode, **45 s** when seeking past the first minute.
- If the stream is still `buffering` with no error when the watchdog fires, it now
  grants one more window ("Still preparing this title...") instead of tearing the
  stream down. Counter resets once playback starts.
- Installed on two Roku sets.

## 0.1.34 (00037) — the TV does 1080p; we were capping at the UI size
- `DetectCaps()` took the video cap from `GetDisplaySize()`, which is the **UI /
  graphics surface**, not what the panel can display. Roku renders the UI at 720p on
  this set to save memory, but `GetVideoMode()` reports **1080p** and it plays 1080p
  video fine.
- Probed on device: `videoMode=1080p`, `displaySize=1280x720`, `uiRes=HD 1280x720`,
  `displayType=HDTV`, and `displayProps.height=49` — confirming that
  `GetDisplayProperties()` really does return centimetres (the 0.1.31 bug).
- Video capability now comes from `GetVideoMode()` (falling back to the UI size), so
  the channel advertises `maxh=1080` and the server offers `['1080p','720p','480p','360p']`
  instead of topping out at 720p.

## 0.1.33 (00036) — "Transcode up to 360p" on the Details page
- Same descending-list mistake in a third place: the Details playback line read
  `pb.profiles[Count() - 1]`, the **last** entry, so it reported the worst available
  quality. On a 720p panel the server offers `['720p','480p','360p']` and the page
  said "Transcode up to 360p".
- Added shared `ProfileHeight()` / `BestProfile()` helpers in `utils.brs` and pointed
  both the Details label and the player's `pickProfile()` at them, so there is one
  definition of "best" instead of three ad-hoc loops.

## 0.1.32 (00035) — quality: always picked the worst, and now you can choose
- `pickProfile()` took the **last** entry of the server's profile list. The server
  lists them descending (`1080p, 720p, 480p, 360p`), so it always chose **360p** —
  the opposite of its own comment. It now picks the highest profile that fits the
  device cap, falling back to the smallest if nothing does.
- Combined with the `disp=88` bug fixed in 0.1.31, every Roku stream was being
  CPU-transcoded to 360p.
- **Up** now opens a Quality picker: "Auto (<what auto would pick>)" plus every
  profile the server offers. Choosing one forces the transcode path and restarts at
  the same position. Captions remain on Down.
- `restartForCaptions()` renamed `restartStream()` now that quality uses it too.

## 0.1.31 (00034) — display capability bug: the channel advertised 88 pixels
- `DetectCaps()` overwrote the pixel dimensions from `GetDisplaySize()` with
  `GetDisplayProperties()`, which returns the **physical panel size in centimetres**.
  A 40" set is ~88 x 50 cm, so the channel sent `disp=88&dec=88`.
- The server saw a device that could display 88 pixels, chose the smallest profile and
  CPU-transcoded everything to 360p in a restart loop. Found in the server agent's
  worklog entry for the phone "stuck on Direct Play" investigation.
- `GetDisplaySize()` is now the only source, with a floor that falls back to 1920x1080
  if it returns something implausible.

## 0.1.30 (00033) — safe area and scaling audit
- Player HUD sat at x=80 and ran to 1840, breaching the 96..1824 FHD safe area at both
  ends; moved to x=96 / width 1728. Progress-bar maths corrected to match.
- HUD and wait labels moved onto the bundled NotoSans.
- Audit of every screen's extents recorded in the notes; all others already fit.

## 0.1.29 (00032) — captions fail gracefully
- A failed subtitle attach no longer dumps the viewer back to Details: captions are
  dropped, a toast explains, and playback resumes at the same position.
- Captions picker layout fixed (the 10th row overlapped the hint).

## 0.1.28 (00030) — caption switching
- Playback position was wiped by the restart: `onPosition()` overwrote it with 0 when
  the video stopped, before the new stream was built with `PlayStart`.
- The old transcode session was never stopped before starting a new one.
- Fallback modes were pre-marked as tried, so a failed restart had nowhere to recover.

## 0.1.27 (00029) — captions picker
- **`globalCaptionMode` was never set**, so sidecar WebVTT could never render.
- Burn-in always used stream 1 (`Mid()` index-base bug).
- Replaced blind cycling with a scrollable picker; some titles have 27 tracks.

## 0.1.26 (00028) — captions moved off `*`
- Roku TV firmware intercepts `*` during playback for its own Settings panel, so the
  channel never receives the key. Captions moved to **Down**.

## 0.1.25 (00027) — `PlayerVideo`
- Video subclass so `options`/`info` reach the screen on non-TV Roku devices.

## 0.1.24 (00026) — Details lockup fixed
- A hidden-but-attached button kept focus while being excluded from the navigation
  list, so every key fell through. Repro: mark watched, go back, reopen.

## 0.1.23 (00025) — action-row gap
- `LayoutGroup` reserves space for invisible children; the row is now positioned
  manually.

## 0.1.22 (00024) — watched toggle responds immediately
- Optimistic label flip with revert on failure; the error path previously reported
  "Could not load details" and the success path flipped instead of setting.

## 0.1.21 (00023) — Details actions
- "Mark watched" appeared unselectable: `paint()` observed the screen's `focusedChild`,
  but the buttons live inside a LayoutGroup, so it never re-ran.
- Added "Play from start" and "Read more" (modal synopsis).

## 0.1.20 (00022) — Search
- Keyboard dropped the first key of every row (A, K, U, 5) — `Mid()` index base.
- Keyboard panel overlapped the results grid by 88px.
- Premium pass: real input field, NotoSans throughout, contextual empty states.

## 0.1.19 (00021) — generated library artwork
- Five bundled per-kind tiles; a real cover from the server still wins.

## 0.1.18 (00020) — libraries grouped by server
- One row per share, using `share.name`. Removed the opaque nav-rail background that
  showed as a black column once the scrims became translucent.
- `LibKindLabel` rendered "other" as "Oher" — `Mid()` again.

## 0.1.17 (00019) — grid cell sizes
- `LibraryScreen.brs` overrides the XML at runtime; the XML edits in 0.1.16 had no
  effect. Resizing `PosterItem` had also broken the Search and Details grids.

## 0.1.16 (00018) — Libraries screen
- Grid ran 104px past the safe edge; focus ring clipped; names truncated.

## 0.1.15 (00017) — scrims and poster clipping
- Bottom scrim was a solid slab ending at 920 with the backdrop reappearing below;
  replaced with a long smoothstep gradient reaching the screen edge.
- Row label reserve meant the row height had to cover `54 + item`.

## 0.1.11–0.1.14 (00012–00016) — Home screen
- `RowList` swallows up/down, so the screen's `onKeyEvent` never ran and focus could
  not leave the rows — fixed with the `HomeRows` subclass.
- First poster clipped by the focus scale; single row; nav rail narrowed to 96px.

## 0.1.10 (00011) — nav rail icons
- Text labels replaced with generated 40px icons, tinted via `blendColor`.

## 0.1.9 (00010) — first build from the share
- The `roku/` source tree was stale (0.1.4); 0.1.5–0.1.8 had shipped as zips only.
  Resynced from `movinite-roku-0.1.8.zip` and rebuilt.
- Fixed the Details "Watched" button never showing focus (`Poster` has no `color`).
