# Changelog

## 2.13.1 -- 2026-12-12
**A seek near the end of a film no longer stops playback after a server restart, and Skip Credits no longer jumps over closing text cards.** Changes in `app/transcode.py`, `app/server.py`, `app/skipintro.py` and `app/db.py`; version 2.13.1. No schema change (one `meta` key). Tests in `tests/test_v2131.py`.

A film stopped six minutes before its end. The server had been restarted mid-film; the player kept its playlist and carried on, and the server rebuilt the stream from a segment request. An hour later auto Skip Credits made the player seek, the player reloaded the stream's init file, and the server answered 500.

- The init file of a running encode is served as long as the file exists. Before, once housekeeping had deleted the encode's first segment (40 segments behind the playhead), the init request went looking for that segment: on a short list it was refused (500), on a whole-film list the encode was restarted at its old start.
- A whole-film playlist (`full=1`) now marks its segment and init URLs with `full=1`, and those routes set the flag on the session. A stream rebuilt after a restart from one of those requests keeps whole-film rules. Before, only the playlist request set it, so the rebuilt stream was treated as a short list.
- Credits found by black detection: white text on black counts as black, so the marker sat at the cut to black even when still text cards (an epilogue) came before the credits. The first 150 seconds of the black stretch are now decoded in full (2 threads, `nice 15`) and the marker moves to where the picture starts to move for 10 seconds or more. If the picture moves from the start, or never moves in those 150 seconds, the marker stays where it was. Still cards that are credits are skipped later too; that only makes Skip Credits appear later.
- Existing credits markers from black detection are checked again once after the update. Those titles show no Skip Credits until the idle job has redone them (recently played titles first).

## 2.13.0 -- 2026-12-07
**Skip Intro / Skip Credits markers now reach movies.** Changes in `app/preload.py`, `app/skipintro.py` and `app/server.py`; version 2.13.0. No database change. Tests in `tests/test_v2130.py`.

Some movies showed no Skip button, because the background marker job had never reached a movie (none of the movies on one server had been checked, and only 52 of 1,018 episodes had markers). Three things kept it from them:
- The idle loop ran trickplay first and returned after one title (about two minutes each), so with a trickplay backlog the marker job never got a turn.
- Markers always started with TV seasons, and only looked at the 80 largest seasons, so movies were never picked.
- A block of 40 titles waiting for a retry could hide every other movie.

- Trickplay and markers now take turns. A marker turn is a time slice (up to 60 seconds, several titles); a turn with nothing to do hands over to the other job. Playback still comes first: nothing runs while someone is watching.
- Titles that were played or started in the last 7 days, and titles somebody opened (item page or player) that have no markers yet, are done first, newest first. An episode is done together with its season, which gives better intros.
- After that, movies and TV seasons take turns (no 80-season cap; retry rows still in their wait no longer block the list).
- Movies: chapter titles give the intro and credits; otherwise black frames and silence at the end give the credits (key frames only, 2 threads, `nice 15`, so a 4K film is not decoded in full). Without chapters the intro stays empty (nothing is guessed). A processed title reports `ready` or `none`, never `pending`.
- Opening an item with no markers asks for them (`GET /api/items/{id}` and `/markers`); the work happens later in the idle job, never during playback.

ACME DNS-01 and the invite-link HTTPS-behind-proxy case are still planned.

## 2.12.9 -- 2026-12-07
**Auto-skip intros / Auto-skip credits now stay on.** Change in `app/auth.py`; version 2.12.9. No database change. Tests in `tests/test_v2129.py`.

Since 2.3 the toggles (phone Account screen, web My account, Settings app) saved with `PUT /api/me/prefs`, and the value was written to the `users` table. But the signed-in user lookup (`auth._load`) never read the `auto_skip_intro` / `auto_skip_credits` columns, so `GET /api/me` always reported them as off. Reopening the Account screen showed the switches off again, and the players, which read the setting from `/api/me`, never skipped.

- The sign-in lookup now includes both columns, so `/api/me` reports what was saved, right away and after a relaunch or on another device.
- Fixes it for every client without an app update: Android phone and Android TV player (`PlayerActivity`), the web player and the Settings app all read `/api/me`.

ACME DNS-01 and the invite-link HTTPS-behind-proxy case are still planned for 2.12.9 or later.

## 2.12.8 -- 2026-12-07
**Long IPv6 addresses stay inside the Now playing card (Settings > Activity).** Changes in `app/static/app.js` and `app/static/style.css`; version 2.12.8. No database change. Tests in `tests/test_v2128.py`.

On Settings > Activity, a Now playing card for a viewer on IPv6 showed the full address, for example `iPhone / iPad · Safari · 2001:db8:… · 2 min`, and on a narrow card the address ran past the card's right edge.

- A long IPv6 address is shown as its first 4 groups plus "…"; the full address is in the `title` tooltip. IPv4 and short or compressed IPv6 are unchanged.
- The same shortening is used in the Activity list and in Signed-in devices (My account, and Users > Devices).
- Now playing cards are at least 320px wide on desktop (`minmax(min(100%,320px),1fr)`) and never wider than the row, so a long address cannot push a card past the panel (on a 390px phone the old card was 13px wider than its grid). Cards have `min-width:0; overflow:hidden`, and the detail lines wrap long words (`overflow-wrap:anywhere`).
- **Settings tabs:** each Settings tab has an icon to its left (inline stroke SVGs in the same style as the sidebar and phone tab bar). The bordered pills are gone: no border and no filled background. Unselected tabs are muted gray and lighten on hover; the selected tab's icon and text turn the theme purple (`--acc-text`) with a short purple underline. Keyboard focus shows a purple outline, `aria-selected` is unchanged, and on phones the row still scrolls sideways. Library and season tabs (also `.tabs`) keep their pills; the rules are scoped to `.set-tabs`. TV focus rings are unchanged.

ACME DNS-01 and the invite-link HTTPS-behind-proxy case move to **2.12.9**.

## 2.12.7 -- 2026-12-07
**Shared libraries show their titles for viewers who do not have "All libraries".** Changes in `app/guard.py`; version 2.12.7. No database change. Tests in `tests/test_v2127.py`. The exact version pin in `tests/test_v2126.py` now accepts 2.12.7 or later.

The request guard's allow-list was only the positive ids in `user_libraries`. Shared libraries use a negative id and are granted in Settings > Sharing (`visible_to`), so a restricted user could see "2044 items" with an empty grid, and a Home row with no posters. The library list hid the shared library entirely. 2.7.7 already skipped the 404 for a shared *title* path; scrubbing the JSON and `/api/libraries` were never updated.

- `allowed_with_remotes` adds the shared library ids `fed.list_remote_libraries` already allows for that user.
- `/api/libraries/{id}/...` also matches a negative id, so a user who may not see that share gets 404 rather than an empty 2044-item grid.
- A user who is not in `visible_to` still does not see the library.

ACME DNS-01 and the invite-link HTTPS-behind-proxy case move to **2.12.8**.

## 2.12.6 -- 2026-12-07
**CPU and GPU temperatures on the Server status card.** Changes in `app/temps.py`, `app/sysstat.py`,
`app/static/app.js`, `app/static/style.css`, `app/version.py`; version 2.12.6. No database change.
Tests in `tests/test_temps.py` and `tests/test_v2126.py`. The exact version pins in `tests/test_v2124.py`
and `tests/test_v2125.py` now accept 2.12.6 or later.
Background: the status card already showed CPU, RAM and GPU *use*, but not how hot the chips were.

- **`/api/system/status` includes `temps`.** `{cpu_c, gpu_c, gpu_name}`, each `null` when that reading is
  not available. Values are whole degrees Celsius.
- **The card shows "CPU 54 °C" and "GPU 61 °C".** The row sits under Swap. A reading turns amber at
  80 °C and red at 90 °C. "n/a" is used when only one side is missing. The row is hidden when both are
  null (typical on a VM with no sensors). The top-bar tooltip includes the same numbers when they exist.
- **Readings come from sysfs hwmon, with no root and no new packages.** The CPU figure is the hottest
  package: k10temp/zenpower Tctl or Tdie, coretemp "Package id N", then any remaining coretemp/zenpower
  reading, then acpitz. The GPU figure is amdgpu junction (else edge), then i915 or xe `temp*_input`,
  then nvidia-smi if it is on PATH (1.5 s timeout). Results are cached for 5 seconds. `MS_HWMON_DIR`
  points the reader at a fake tree in tests; `MS_NVIDIA_SMI=off` disables the nvidia-smi fallback.
- **An Intel Arc card may show GPU n/a.** On current i915, some Arc cards expose energy and power in
  hwmon but no `temp*_input`. If a later kernel or the xe driver adds a temperature file, this build
  will pick it up with no further change.
- **ACME DNS-01 and the invite-link HTTPS-behind-proxy case move to 2.12.7.**

## 2.12.5 -- 2026-12-07
**Accept a shared server with clear feedback, and show titles as they arrive.** Changes in `app/fed.py`,
`app/static/app.js`, `app/version.py`; version 2.12.5. No database change. Tests in `tests/test_v2125.py`;
`tests/test_v271_ui.py` expects the new confirmation.
Background: adding a share link on another server, then clicking Accept, looked like nothing happened. The
browser waited for `POST /api/sharing/accept` until the first catalog sync finished. That sync held one
SQLite write for every title page and every poster fetch, so a 2000-title library could take many minutes,
lock the database (`database is locked` in trickplay), and leave the library header showing the offered
item count over an empty "No videos found" grid.

- **Accept returns after pairing.** The confirm request creates the peer, then starts the catalog sync in a
  background thread and waits at most 3 seconds so a small local share still finishes in-request. A slower
  sync continues in the background; the existing fed-sync loop also refreshes later.
- **The Add a shared server dialog (Settings > Sharing) tells you what happened.** Accept shows "Adding…" and
  is disabled while the request runs; Continue shows "Checking…". On success the dialog closes, the shared
  list and the library rail refresh, and a toast says "Added <name>, syncing titles...". If the server
  was already connected, the preview says so and the toast is "was already added, syncing titles...". On
  failure the dialog stays open and the server's error (for example the HTTPS requirement) is shown inline.
  The link-based "Add to my server" path uses the same wording and busy state.
- **Catalog pages commit as they arrive.** `_sync_items` no longer runs inside the outer write. Each page of
  200 titles is committed in its own transaction and `item_count` is the number of rows actually stored. A
  new remote library starts at 0, so the UI does not show the pair-time count over an empty grid. Poster
  fetches (`_cache_art`) run after the titles are visible, never while a write is held.
- **The empty grid says it is syncing.** When `last_sync` is still empty, the library page shows "Syncing
  titles from the other server…" instead of "No videos found", the header says "Syncing…" (or "N so far,
  syncing"), and the page polls every 4 seconds until the first sync finishes. The Sharing card says
  "syncing titles" until then.
- **ACME DNS-01 moves to 2.12.6.** The invite-link / `_base_url` HTTPS-behind-proxy case is also left for
  a later build (setting the invite link remains the workaround).

## 2.12.4 -- 2026-12-05
**The GPU does the work (MS-120).** Changes in `app/transcode.py`, `app/hwaccel.py`, `app/server.py`, `app/fed.py`,
`app/sysstat.py`, `app/hdr.py`, `app/static/app.js`, `.env.example`; version 2.12.4. No database change.
Background: on an AMD Vega 8 iGPU (Ryzen 5 3500U, 3 GB carve-out), two 4K seeks that started 3 s apart both missed the
20 s "no output" deadline. Both were moved to CPU decode for good, one ran at 410-610 % CPU, and a phone's later 480p
step reused the sticky stage and fell to libx264. The GPU was busy, not broken.

- **Slow is not failed.** A GPU run gets 45 s (was 20 s) for its first segment when the source is 4K or other GPU sessions
  are running. When ffmpeg is still alive at that point, the stream moves to CPU decode only if the CPU is idle, and only
  for that run: the next start (a seek) tries the full GPU path again. The stage becomes sticky only when the stream's
  next full start is slow as well. An ffmpeg error or non-zero exit is still a real failure: one hardware retry, then a
  sticky fallback, as before.
- **Never onto a busy CPU.** Before moving a stream to `enc` (CPU decode) or `cpu` (libx264), the server checks the
  1-minute load per CPU thread (busy at 0.5 or more, `MS_CPU_BUSY_LOAD`) and whether another stream is already decoding a
  4K source on the CPU. If the CPU is busy, a slow run stays on the GPU and keeps going; a run that really failed ends
  with "Server busy, try again shortly" (HTTP 503) instead of starting a software decode that cannot keep up. A slow start
  of a 4K source never drops to libx264.
- **A step-down starts on the GPU again.** A new quality or title on the same device does not inherit a stage chosen
  because of a slow start. A <=480p output from a 4K source never starts on libx264 while the full GPU path has not failed.
- **4K GPU starts take turns.** A 4K `full` start waits until the previous 4K start has its first segment, for at most 8 s.
- **Smaller VAAPI surface pool on small-VRAM AMD cards.** `-extra_hw_frames` / `hwupload extra_hw_frames` is 24 instead
  of 64 on AMD cards with 4 GB of video memory or less (`MS_VAAPI_EXTRA_FRAMES`, 8-128, overrides). Measured on the Vega 8,
  standalone ffmpeg, 4K HEVC 10-bit to 1440p/1080p H.264, 40 s each: one stream 1.51x at both values (peak VRAM 843 vs
  1202 MiB). Three streams: 0.57x vs 0.53x, peak VRAM 2395 vs 2854 MiB of 3072. All frames were delivered and nothing
  stalled. Three 4K streams are still below real time on this chip, so its suggested limit is 2. Intel (Arc) and larger
  cards keep 64.
- **The transcode limit counts GPU work.** "Max simultaneous transcodes" is now in cost units: a 4K-source transcode
  counts as 1, a 1440p-or-smaller source as 1/2, remux and audio-only as 0. Without a GPU every transcode counts as 1. Left
  empty, the limit is suggested from the card (`suggested_max_transcodes()`): 2 for an AMD GPU with 4 GB of video memory or
  less, otherwise the old default 4 (`MS_MAX_TRANSCODES` and a number set in Settings still win). Settings > Transcoding
  explains what the number counts, shows the suggestion and the current use. Shared-server (peer) streams use the same
  units, and one unit stays free for local viewers.
- **At the limit a new viewer gets "Server busy, try again shortly".** `transcode.admit()` is the one at-cap rule. The
  newcomer is refused with HTTP 503 (`Retry-After: 30`, `X-MOXMUS-Busy: 1`) on the playlist, init and segment routes. The
  newcomer is not stepped down first, and nobody already watching is stopped (up to 2.12.3 the least recently used session
  was evicted with reason `cap`). A quality step on a device that is already streaming frees its own slot first, so it is
  never refused for itself. Sessions already past the 90 s idle timeout are cleaned up before the check. The web player shows
  the message in the player with "Press play to try again" (hls.js and Safari's native HLS), with no quality step-down or
  "Playback error". The Android player (2.9.10 and later) already shows a 503's sentence and retries after Retry-After.
  A peer's stream at the limit gets the federation "busy" answer.
- **Server status shows the bottleneck.** A "Transcode limit" row shows the units in use, "GPU-bound" or "CPU-bound", and
  VRAM use on AMD (`gpu_busy_percent` only counts the 3D engine and made a full video engine look idle).
- `.env.example` no longer sets `MS_MAX_TRANSCODES=3`, so new installs use the suggested limit. Existing `.env` files are not
  touched (update.sh never edits `.env`), and a number set in Settings still wins over both.
- ACME DNS-01 (Let's Encrypt through the Cloudflare API) moves to **2.12.5**.
- Tests: new `tests/test_v2124.py` (73 checks); `tests/test_v177.py` now expects the newcomer to be refused at the cap, not an
  eviction; `tests/test_v2100.py` checks a dead run is still caught after `stall_limit()` with a free CPU.

## 2.12.3 -- 2026-12-05
**Getting started dropdown matches Server status.** Changes in `app/static/style.css`, `app/static/app.js`; version 2.12.3.
No database change. All 2.12.2 behaviour is unchanged (closed by default, admins only, web browser only, no flicker during a
scan, Hide guide, re-openable from Settings).

- **Same panel as Server status.** The menu now uses the shared popover chrome (background, border, 16px radius, shadow and
  blur) that `.ss-panel` already had, instead of the older glass-purple card. It is the same 340px wide, drops 8px under the
  top bar, and on a phone (under 820px) becomes the same full-width sheet (`left/right: 10px`, `top: 58px`).
- **Same header, sections, rows and footer.** The title "Getting started" sits on the left with "3 of 8 done" muted on the
  right (the `.ss-h` header). A "Steps" label uses `.ss-sub` (small caps, muted). Rows use the same 13px type, tighter
  spacing and hairline dividers; the next step is marked with a purple edge and a Next tag, not a filled purple card.
  The footer is the `.ss-foot` line `Full guide · Hide guide`, like `Refreshes every 4 s · Who can see this`. Check and ring
  icons use the panel accent (purple), not green.
- ACME DNS-01 (Let's Encrypt through the Cloudflare API) moves to **2.12.4**.
- Tests: new `tests/test_v2123.py` compares computed styles with the Server status panel at desktop and phone widths.

## 2.12.2 -- 2026-12-05
**Fixes from the first real install of 2.12.1.** Changes in `app/mailer.py`, `app/server.py`, `app/static/app.js`,
`app/static/index.html`, `app/static/style.css`, `install.sh`, `update.sh`; new `reset-firstrun.sh`. No database change.

- **"Send a test email to myself" now works and answers** (setup wizard Email step and Settings > Email). Cause: the button
  was rendered disabled until an address had been saved, and nothing saved the typed values first (only Continue or Save
  did), so on a fresh server the click never reached the server; in Settings a successful test redrew the page and wiped
  its own message, and the server retried for up to 21 s with no feedback. Now the button is always enabled, saves what was
  typed (only if it changed), shows "Sending...", then "Test email sent to ..." or the failure with the mail server's own
  reply (for example `535 5.7.8 Username and Password not accepted`). A test uses no retry delays, so the answer takes
  seconds. Nothing typed gives "Type your Gmail address and the app password first". The server log gets the reply too
  (never a password). `POST /api/smtp/test` with nothing saved: 409 "Type your email address and app password first".
- **Getting started moved to the top bar.** The panel on Home and Settings is gone. A "Getting started" button with the
  progress ("3 of 8") sits in the middle of the top bar (administrators, in a web browser only); it opens a menu of the
  eight steps with a tick for each, the next step highlighted, and a click goes to the right Settings tab or dialog (Add a
  library opens the dialog; Connect your apps opens moxmus.com/download). It is **closed by default**, also after the setup
  wizard, which no longer opens anything. Manual steps have their own tick box. **Hide guide** (also offered when all eight are
  done) removes the button; Settings then shows "Show Getting started in the top bar", and the Welcome page of an empty
  server keeps its Getting started link. On phones it is a compact button (just the progress) with a sheet under the bar.
- **No flicker while a scan adds titles.** Cause: the guide was part of the page that Home redraws every 5 s while titles
  arrive, so it was destroyed and rebuilt (with a fresh fetch) each time. The menu is built once outside the page; ticks,
  the count and the "Scanning now" note are updated in place at most every 12 s (and about a second after a change you make).
  The scan Activity pill gives way to it (it gets the room right of the button, and is hidden on windows under 1180 px).
- **Not in the apps.** The button, its menu and the Settings "show it" button are not shown in the Android / Android TV app
  (its WebView says `MediaServerAndroid/<version>` in the user agent and adds the `MSAndroid` bridge), any Android WebView,
  or a Roku user agent. The Roku channel and the Settings app are native and never load the web page.
- **install.sh in a home folder.** Unpacked under `/home` or `/root`, it now says the service user cannot read it, copies the
  code to `/opt/media-server` (keeping `.env`, `data/`, `.venv`, `backups/`) and installs from there, instead of stopping with
  "FAILED: ... Move it somewhere like /opt".
- **`reset-firstrun.sh`**: start again and see the wizard: stops the service, moves `data/` to `data.before-reset-<date>`, keeps
  `.env` and the HTTPS certificate, makes a new `SETUP_CODE` and starts. `install.sh` / `update.sh` delete a `SETUP_CODE` left
  from before the administrator existed.
- **Hardware transcoding on AMD (and other non-Intel-Arc) cards.** The test server (AMD Radeon Vega, Mesa radeonsi, ffmpeg 5.1)
  showed "No usable encoding entrypoint found for profile VAProfileH264High" on the Transcoding tab. Cause: MOXMUS always
  asked VAAPI for the low-power encoder (`-low_power 1`, VAEntrypointEncSliceLP, which Intel Arc has), while AMD and older Intel only
  offer the standard one (EncSlice). So the test failed, Auto chose "off", and every transcode would also have asked for the
  missing entry point and fallen back to the CPU. Now the test encode reads `vainfo` when it is installed and tries the standard and
  the low-power encoder with the High, Main and Baseline H.264 profiles (Intel first tries low-power, others the standard one), keeps
  the first combination that works per video card (saved in the setting `hw_vaapi`) and real transcodes use it. On the test server
  the standard encoder with the High profile works (a test encode through the service user: VAAPI default OK, `-low_power 1` fails;
  HEVC likewise; QSV not available, no NVIDIA). A server whose automatic detection wrote "off" with the old logic is tested once more at
  the next start (a choice made by a person is never touched).
- **Shader cache warning.** ffmpeg / Mesa wrote to `$HOME/.cache`, and the service user's home is the root-owned install folder:
  "Failed to create /opt/media-server/.cache for shader cache (Permission denied)". The server now points `MESA_SHADER_CACHE_DIR` at
  `data/cache/mesa` (all ffmpeg runs inherit it; `install.sh` creates `data/cache`) and the harmless cache / libva lines
  are left out of error texts.
- **Plain-English hardware status.** Settings > Transcoding and the wizard's Hardware transcoding step show a short message (working,
  off, no card, or why the card can't be used, with the command that fixes a permission problem) and keep the raw ffmpeg text under
  "Technical details". When no mode passes a real test encode, Auto stays off, videos are converted on the CPU (software x264) and
  playback keeps working; the message says so. `GET /api/hw` gains `summary` and per-test `friendly`, `variant`, `attempts`.
- ACME DNS-01 (Let's Encrypt through the Cloudflare API) moves to **2.12.4** (2.12.3 is the Getting started / Server status match).
- Tests: new `tests/test_v2122.py` (headless Chrome with a fake SMTP server: the test button in the wizard and Settings before
  and after saving, sending / success / the server's error, no password in the message or the log, a temporary error answered
  at once; closed by default; the same DOM nodes and an open menu through a real scan; the Activity pill never overlaps the
  button; install.sh from a home folder and reset-firstrun.sh with shimmed sudo / id / systemctl). `tests/test_v2117.py` and
  `tests/test_v2121.py` now check the top-bar menu (centered, closed, ticks, hide / show again, phone, apps and non-admins). New
  `tests/test_v2122_hw.py`: mocked ffmpeg / vainfo for an AMD card, an Intel Arc card, a Main-only card and a card that encodes nothing; the
  one-time retest; the cache directory; the Transcoding tab with a friendly message and Technical details.

## 2.12.1 -- 2026-12-05
**First-run setup wizard in the browser (MS-118).** Built on 2.12.0 (built-in HTTPS) brought up to date with 2.11.7, so
nothing in the installed 2.11.7 is lost. New `app/firstrun.py`, `setup-code.sh`; changes in `app/server.py`, `app/tls.py`,
`app/cli.py`, `app/static/app.js`, `app/static/style.css`, `install.sh`, `update.sh`. No database schema change (progress is
the settings key `firstrun_state`).

- **Claim with a setup code.** A new install no longer makes an `admin` account with a random password. `install.sh` prints a
  one-time setup code (`XXXXX-XXXXX`, 10 characters without look-alikes) next to the address, saves it root-only in
  `/opt/media-server/SETUP_CODE` (600), and the server keeps it in `data/secrets/setup-code` (600, service user) and writes it
  to the service log at every start while nobody has an account. `sudo bash setup-code.sh` shows it, `--new` replaces it.
  The code stops working the moment any account exists (the file is deleted). Wrong codes: 5 per address per 15 minutes and
  30 per hour for the whole server, then HTTP 429. A right code gives a 2-hour `ms_setup_claim` cookie (HttpOnly,
  SameSite=Strict, Secure on https, path /api/); only that browser can create the administrator.
- **Eleven steps**, required ones marked: 1 Claim, 2 Create the administrator (username, password, reset email),
  3 Secure connection (CA and certificate fingerprints; keep the built-in certificate, upload your own PEM pair, or add your
  own domain names to the built-in certificate; "Send browsers to HTTPS"), 4 Name, language and region (`server_name`,
  `tmdb_language` as `lang-REGION`), 5 Add libraries (the existing Add library dialog: Folder / SMB / NFS / Existing
  connection, Browse, more than one; the first scan runs in the background and the table updates), 6 TMDB key, 7 Hardware
  transcoding (detected cards, on = Auto, off), 8 Email (app password / SMTP, test email), 9 Away from home (Public address,
  Trusted proxies), 10 Invite people (the existing Invite dialog and Add a user by hand; says All libraries leaves out
  Photos), 11 Finish (summary with Change links, live scan progress, a QR code and the address for the apps,
  moxmus.com/download). Steps 3 and 5 can't be skipped, the server checks too; the others have "Skip for now".
- **Resumable.** Every Continue / Skip / Back saves the step on the server (`PUT /api/firstrun/step`). Reloading, closing the
  tab, or signing in from another browser opens the wizard at the saved step (before the administrator exists, the claim
  cookie brings you back to step 2).
- **Only while setup is unfinished.** `GET /api/firstrun` is active only when the database has no users, or the
  administrator was made by the wizard (`firstrun_state.by_wizard`) and Finish wasn't pressed. Servers installed or updated
  from earlier releases (users and no `firstrun_state`) never see it; `/api/firstrun/*` answers 409 / 410 there.
- **Finish** lands on Home with the 2.11.7 Getting started guide on top (open, and "Reach it away from home" ticked when a
  public address or trusted proxy was set; the automatic ticks come from the server as before). Dismiss takes it off Home.
- **Old first-run form removed.** `POST /api/setup` (used by MOXMUS Settings' first-run screen) now also needs the code:
  `setup_code` in the body, or the wizard's claim cookie. Without it: 403 "This server needs its setup code first...".
- **install.sh --create-admin** keeps the pre-2.12.1 behaviour (user `admin`, random password in `ADMIN_PASSWORD`, no
  wizard). `app.cli init` makes no account unless `MS_ADMIN_PASSWORD` is set; `update.sh` keeps `SETUP_CODE` and says when
  setup is unfinished.
- **Settings > System > HTTPS** gains the same controls: upload a certificate and key, "Extra names" (`https_names`, added
  to the built-in certificate), and "Send browsers to HTTPS" (`https_redirect`, off by default). The redirect is a 307 for
  the web page `/` only, on plain HTTP, straight from a browser: never the API, streams, the Roku channel, or a request with
  X-Forwarded-* / Forwarded headers (a reverse proxy).
- API errors with `{message, code}` details now show the message in the web page instead of JSON.
- ACME DNS-01 (Let's Encrypt through the Cloudflare API), planned as "2.12.1" in the 2.12.0 notes, moves to 2.12.4 (2.12.2 is the first-install fixes; 2.12.3 matches the Getting started menu to Server status).
- Tests: new `tests/test_v2121.py` (unit: code format / file modes / rotation / per-address and global limits / used-up
  code / CLI / upload checks / installer pieces; headless Chrome over the built-in HTTPS port on a brand-new server: plain
  HTTP warning, wrong and expired codes, claim, resume after reload and from another browser, every step with TMDB and Email
  skipped, the redirect, two libraries and their first scans, a user and an invite, Finish, Home with the guide; a data dir
  made by the 2.11.7 code shows no wizard). `tests/test_v2117.py` now makes its administrator before the server starts.

## 2.12.0 -- 2026-12-04
**Built-in HTTPS, on by default.** The server now also serves HTTPS on port 8443 with its own certificate; plain HTTP on 8099 keeps working exactly as before. New `app/tls.py`; `app/server.py`, `app/auth.py`, `app/guard.py`, `app/static/app.js`, `update.sh`, `install.sh`, `.env.example`, `requirements.txt` (cryptography >= 42). No schema change (stays 17). The systemd unit is not changed.

- **How it runs.** A second uvicorn server for the same app, started from the app's startup hook in the same process, on a socket bound by the app (a busy port is an ordinary logged error), with lifespan off and the main server's signals chained to it. Nothing about HTTPS can stop the server: every failure is logged, shown in Settings and `/api/tls/info`, and retried every minute, and HTTP keeps serving.
- **Certificates.** First start (also the first start after this update) makes a per-server local CA (EC P-256, 10 years) and a server certificate signed by it (EC P-256, 90 days, serverAuth) covering the hostname, `<hostname>.local`, `localhost`, `127.0.0.1`, `::1`, every LAN address, the Public address host and `MS_TLS_NAMES`. It is re-made 30 days before expiry and when the names or addresses change, and the running listener loads it without a restart (open streams are not touched). Files in `data/secrets/tls/` (folder 0700, files 0600), so update backups include them; a rollback to a backup from before 2.12 keeps today's CA.
- **Pinning.** `GET /api/tls/info` (no sign-in; certificates are public in every handshake anyway) gives the CA and server certificate SHA-256 (hex and colon form), the base64 SHA-256 of each public key, names, expiry and `pin` (the CA for this server's own certificate). `GET /api/tls/ca.pem` and `/api/tls/ca.crt` download the CA. Apps pin the CA, so renewals and address changes do not break the pin.
- **Settings > System > HTTPS.** On/off switch, the address, both fingerprints, expiry, names covered, CA download, "Make a new server certificate", and an optional own certificate (full chain + key paths; checked before saving; picked up when the files change; a broken one falls back to the server's own certificate with a warning). `MS_HTTPS=off` in `.env` turns it off and wins over the switch; also `MS_HTTPS_PORT`, `MS_HTTPS_HOST` (default: the main server's `--host`, so a proxy setup on 127.0.0.1 stays local), `MS_TLS_CERT`/`MS_TLS_KEY`, `MS_TLS_NAMES`.
- **Cookies.** `ms_session` is Secure only on https: the built-in port, or `X-Forwarded-Proto: https` from a trusted proxy (an untrusted client can no longer set the flag with that header). A plain-HTTP sign-in from the web page (its requests now carry `X-MS-Web: 1`; native clients and Roku never get it) also sets `ms_http_session`, because a browser that once signed in over https keeps a Secure `ms_session` for the host and silently refuses an http page's replacement; `ms_session` stays the last Set-Cookie so clients that keep one value per header name still get it. Sign-out clears both.
- **Links.** On the built-in port with the server's own certificate and no Public address, invite, server-share and reset links use `http://<host>:<HTTP port>`, because other people's apps, browsers and servers do not trust the local CA yet. With an own certificate or a Public address nothing changes. Play on TV, CORS and the same-network offer are unchanged (the offer stays `http://<lan>:8099`).
- **update.sh / install.sh.** No unit change; update.sh prints the HTTPS address and whether it answers, and both say to open TCP 8443 in a firewall if one is used (neither touches the firewall). Rollback restores `data/secrets` with per-file modes (it used to `chmod 600` every entry, which would have locked the new `tls/` folder).
- **Not in 2.12.0:** Let's Encrypt (DNS-01 through the Cloudflare API) is left for 2.12.1; app pinning comes in Settings 1.0.7 and Android 2.11.0; Roku keeps HTTP on the LAN.
- Tests: new `tests/test_v2120.py` (certificate files and modes, names, renewal on address change, both listeners with a real uvicorn, TLS handshake and chain check against the downloaded CA, TLS 1.0/1.1 refused, `/api/tls/info`, cookies, links, on/off, reload without restart with an open connection, own and broken certificate, busy port, unreadable CA, `MS_HTTPS=off`, clean stop, script checks).

## 2.11.7 -- 2026-12-05
**Settings > Getting started: a first-time setup guide for admins.** `app/static/app.js`, `app/static/style.css`. No server code or schema change (stays 17).

- A panel under the Settings tabs (every tab, admins only) with eight steps: sign in as the administrator, add a library, let the first scan finish, add a TMDB key (optional), add people and choose their libraries, connect apps and TVs, share a library with another server (optional), reach it away from home (optional). Each step uses the real labels of the screen it points to and has buttons that open that tab (the library step has **+ Add library** itself).
- The users step says that **All libraries** covers movies, TV and music (including libraries added later) and does not include Photos: tick each Photos library by name; the user then sees the whole library.
- Ticks come from the server: a library exists, a scan has found titles (a finished scan with no files shows a hint), another user or a pending invite exists, a TMDB key is saved and on. Apps, sharing and remote access cannot be known, so those steps have a tick the admin sets. A change made in the page clears the cached facts, so ticks update at once.
- **Hide steps** / **Show steps** collapses it to a one-line "Next: ..." bar; **Dismiss** hides it and leaves a **Getting started guide** button to bring it back. The choice and the manual ticks are kept per user in the browser. A new server starts open and stays open while it is being set up; an established server (titles already scanned) starts collapsed. The Home "Welcome!" page for an empty server links to it.
- Tests: new `tests/test_v2117.py` (headless Chrome on a brand-new server: first-run admin, Welcome page, add a library from the guide, ticks, collapse / dismiss / re-open, phone width, no guide for non-admins; synthetic media and fake logins only).

## 2.11.4 -- 2026-12-04
**Turning on a burned-in (PGS / VobSub) caption track mid-film no longer waits half a minute.** `app/hwaccel.py`, `app/transcode.py`. No schema change (stays 17).

- MS-113: on a 4K film the switch took 34 s on the TV. The first ffmpeg run (`vaapi/full`) was given up after 20 s with "no output", then `vaapi/enc` needed 13 s more. The full run was not broken, only slow: a mid-film start decodes 20 s before the wanted frame, and ffmpeg drops that lead-in at the end of the filter graph, so 480 4K frames went through download, CPU overlay and upload first.
- `burn_filter_complex()` takes `lead_s` and puts `trim=start=<lead - 0.5>` at the head of the video chain, on every stage. The output `-ss` is kept and still sets the exact first frame. The caption input is not trimmed. Measured on the Arc for the first 6 s at 4K: full 33.8 s -> 7.8 s, enc 18.4 s -> 8.2 s.
- A VAAPI burn-in now starts at `enc` (CPU decode + GPU encode); `full` stays in the list. With a CPU overlay in the middle, GPU decode buys nothing: steady speed was 0.97x full against 1.56x enc at 4K, 2.4x against 2.9x at 1080p.
- Tests: new `tests/test_v2114.py`.

## 2.11.3 -- 2026-12-04
**A page that is never closed now picks up a server update by itself.** `app/static/app.js`. No schema change (stays 17).

- The TV app (and a browser tab left open) kept running the page code it was loaded with. After the 2.11.2 install a TV still showed the old resume label until the app was force-stopped. The page now compares the version in its own `app.js?v=` stamp with `/api/health` when it comes to the front, gets focus or changes screen (at most once a minute), and reloads when they differ.
- It does not reload while a film or music is playing, a photo or slideshow is open, a dialog is up or a text field has focus; the next check tries again. It reloads at most once per version in a tab, so a cache that serves the old page again cannot make it loop.
- Before reloading it waits 3 s and looks again, and it holds off for a few seconds after the Android app's `playInWebPlayer()` or `__msNativeClosed()` calls: the page becomes idle and visible at the very moment the app hands a film back to the in-page player, and a reload then would lose that one call.
- The fix arrives one update late by nature: a page loaded from 2.11.2 or earlier does not have this check and still needs one restart to get 2.11.3.
- Tests: new `tests/test_v2113.py` (the check runs under node with a stand-in page).

## 2.11.2 -- 2026-12-04
**Skipping back many times in a row no longer ends in a 45 second hold; the film page shows the new resume point after the Android player closes; the TV home screen shows the file's running time.** `app/transcode.py`, `app/static/app.js`, `app/static/tv-plex.js`. No schema change (stays 17). These were written as 2.10.1 before 2.11.0 existed and are carried over; the cached-clip audio fix from that work is already in 2.11.0.

- **Rewinding again and again.** Each -10s press that lands before the converted part restarts ffmpeg five segments (or fewer) further back, and the next press replaces that run before it has output. The restart guard (three starts without output within five segments of each other in a minute) took that for a loop and held all restarts for 45 s; seen on 2026-12-04 on a TV as a picture that did not move. A start asked for by a segment request behind the run, at an earlier place than the last start, now begins a new count (`Session.start(seg, seek=True)`). The same segment asked for three times is still a loop.
- **Film page under the Android player.** The app plays in its own screen on top of the page, and the page kept the resume point from before: after watching to 2:33 and pressing Back, it still offered "Resume from 1:14:54", and pressing it restarted there. The page now remembers that it handed a title to the native player and draws itself again when it comes back to the front (`visibilitychange`, window `focus`, or the app calling `window.__msNativeClosed()`, which player 2.10.7 does). If Resume is pressed before that, it asks the server for the position first.
- **TV home screen running time.** The hero line used the catalogue's running time (the cinema cut) while the film page shows the length of the file, so an extended edition read "2 hr 24 min" on one and "2h 44m" on the other. The hero now uses the file's length and falls back to the catalogue only when there is none.
- Tests: new `tests/test_v2112.py`; more checks in `tests/test_v2101.py`.

## 2.11.1 -- 2026-12-04
**Photo libraries use the same per-user sharing as movies and music.** The Photos screen keeps Albums, Timeline and Slideshow; the extra Scan and Who can see buttons are gone from that header (Scan was already in Settings → Libraries). There is no separate Who can see control. In Settings → Users, a Photos library appears in the library picker next to the others. "All libraries" still means movies, TV and music (and any of those added later); photo libraries stay admin-only until you tick them. The same picker is used when inviting someone. Grants are stored in `user_libraries` (existing `photo_access` rows are copied over). No schema change (stays 17). The phone, TV and web all use this UI, so they pick it up when this server package is installed.


## 2.11.0 -- 2026-12-03
**Photo libraries: albums, a timeline, a viewer and a slideshow, with HEIC, short clips, a fallback copy, per-user sharing and hidden locations.** New `app/photos.py`; `app/db.py`, `app/scanner.py`, `app/auth.py`, `app/server.py`, `app/fed.py`, `app/static/app.js`, `app/static/style.css`. **Schema 17** (a backup of the database is taken first). New Python requirements: Pillow and pillow-heif (pip wheels; no system packages). The version rolls from 2.10.1 to 2.11.0 because this is a new library type, not a fix.

- **New library type "Photos".** Stills (`.jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif`) and video clips in the same folders. Sidecars (`.aae`), `Thumbs.db`, archives and documents are skipped. Albums are the folders; the timeline uses the EXIF date taken, then a clip's QuickTime / `creation_time` tag, then the file time, kept as the camera's wall clock. Photo facts live in the new `photo_meta` table.
- **Fallback copy.** A photo library can have a `fallback_path` (Add / Edit library): the same photos on another share. Only the main folder is scanned; when a file can't be read there, the same relative path in the fallback folder is used. Each photo shows once.
- **Images.** Thumbnails (480 px), previews (2048 px) and TV images (1920 px) are made on first view, turned upright from the EXIF orientation, saved as JPEG with no EXIF, and cached under `data/thumbs/photos`. At most three renders run at a time. HEIC is decoded with pillow-heif; without it a HEIC photo answers 415 and shows a placeholder. `install.sh` / `update.sh` warn when Pillow or pillow-heif won't import.
- **Clips.** Admins get the original file when a browser can play it. Everyone else gets an MP4 with all metadata removed: H.264 / HEVC copied as is, anything else converted to H.264 (at most 720p). Cached, oldest dropped first above 5 GB. Range requests work.
- **Who can see.** Photo libraries are admin-only until an admin shares them with named users (new `photo_access` table, `GET|PUT /api/photos/{id}/access`, "Who can see" on the Photos page). "All libraries" on a user does not include photos.
- **Locations stay hidden.** GPS is read from EXIF / clip tags and stored only in the server database. No API answer contains coordinates; admins get only `has_location`. Thumbnails, previews and non-admin clips carry no metadata. The original file (with its EXIF) is admin-only. Photo libraries can't be shared with another server.
- **Kept apart.** Photo items are not in search, Home rows or Continue watching, and the generic item / file / stream calls answer 404 for them; everything goes through `/api/photos/*`.
- **Web (and the phone app, which uses it).** Albums with covers, counts and dates; Timeline by year and month; a full-screen viewer (arrows, swipe, keyboard, clip playback, details); a slideshow (5 s per photo, clips play through; Enter / Space pause; Esc / Back close); the 1920 px image and the D-pad in TV mode.
- **Add library:** choosing a type fills in the name again (it was left empty since the type buttons got icons).
- Tests: new `tests/test_v2110.py` (live server on a synthetic library) and `tests/test_v2110_web.py` (headless Chrome; skipped without Playwright). `test_v270.py` / `test_v271.py` now accept schema 16 or later.

## 2.10.1 -- 2026-12-03
**A 1080p stream for a surround-capable browser could stop with "Playback error" about six seconds in.** `app/preload.py`. No schema change (stays 16).

- The server keeps a cached opening clip (three segments, 1080p) for resume points and new titles, built with the first audio track in stereo. `apply_to_session()` gave it to any 1080p play. A play that asked for surround then got three stereo segments followed by live 5.1 ones, and Chrome stopped at the join with `PIPELINE_ERROR_DECODE` (audio). Found by QA on 2.10.0 on a 4K title with AAC 5.1; the fault is older than 2.10.0 and only shows when a cached clip exists for the exact resume point.
- The cached clip is now used only when the play has the same audio as the cache: first audio track, stereo output, no burned-in subtitles. Other plays start from live segments as they did when no clip was cached.
- Tests: new `tests/test_v2101.py`.

## 2.10.0 -- 2026-12-03
**A film that had been playing for a while could fail with "HTTP 500" after a skip back; Direct Play starts again in Chrome over https; on the TV film page, Down from "Another way to watch" now lands on Play.** `app/transcode.py`, `app/server.py` (service worker), `app/static/app.js`, `app/static/style.css`. No schema change (stays 16). The version rolls from 2.9.10 to 2.10.0 because the third number stops at .10.

- **False "no output after 20s".** Seen on 2026-12-02 on a 4K transcode twenty minutes in: `vaapi stage full failed (no output after 20s)`, a restart at segment 0 on the slower stage, a second failure, and the stream answered 500. The video card was fine. The stall check asked whether the run's *first* segment was on disk, and `housekeep()` deletes segments more than 40 behind the playhead, so for any long-running stream the answer was "no". One request for a segment that was not there (here segment 0, long deleted) was enough to trip it.
  - A run now notes its first output once (`Session._has_output()`), and the stall check, the died-empty check, `is_runaway()` and `note_empty_start()` use that.
  - A request for a deleted segment behind the playhead is now handled on purpose: it is the viewer seeking back, and ffmpeg restarts there on the same stage. The one exception is the first entry of a short list (no `full=1`), which players ask for by mistake long after the start: that is refused without touching the running encode or the playhead.
- **TV film page.** On a title with other copies and no resume point, Down from the "Another way to watch" row went to "Mark watched" (the button straight below). It now goes to the first button of the main row (Resume or Play).
- **Direct Play in Chrome over https.** The page's service worker passed every `/api/` request through `fetch()`, including a `<video>` element's range requests for `/api/items/<id>/file`. In Chrome the film then never started: no error, a 12 s wait, and the player converted it instead (remux or 720p). The worker now leaves range requests, video / audio / track requests and `/api/items/<id>/file` to the browser. Found by QA on 2.9.10 (both servers; a hard reload, which bypasses the worker, played the same title in 2 s). Not seen on the plain-http LAN address because no worker registers there.
- **"You are on the same network" banner** sat at the bottom centre, over the player's seek bar and the music mini player. It is now under the header and hidden while a film is playing.
- Tests: new `tests/test_v2100.py`.

## 2.9.10 -- 2026-12-02
**"Play on TV": pick one of your TVs from a film page and it plays there in its own player.** New `app/playon.py`, five calls under `/api/play-on/`, a button on the film page (`app/static/app.js`, `app/static/style.css`). **No schema change (stays 16).**

Asked for on 2026-12-02: "Lets do play on TV inside moxmus." This is not Chromecast: the TV plays the file itself (Direct Play, 4K, HDR, the LAN route, all as normal). The server only carries a small request from one signed-in device to another device of the same account.

- **The calls** (all need a signed-in session; a device only ever sees and reaches devices of its own account):
  - `POST /api/play-on/listen` — a TV with MOXMUS open keeps this long poll open (at most 25 s each). Answers `{"command": null}` or one command: `{id, action, item_id, start_s, from_start, audio, sub, from}`.
  - `POST /api/play-on/ack` — the TV reports `playing` or `failed` with a short text.
  - `GET /api/play-on/targets?self=<device>` — the TVs of this account that are listening now (a poll open, or one that ended less than 40 s ago).
  - `POST /api/play-on/send` — ask a TV to play a title. 404 with a reason when that TV is not listening, 404 when the account cannot see the title.
  - `GET /api/play-on/status?id=` — `queued`, `delivered`, `playing`, `failed` or `expired` (not picked up within 30 s).
- **Film page (browser and phone):** a "Play on TV" button next to Mark watched. It lists the TVs that are listening, with "resume from …" and "from the start" for a part-watched title, and says "Open MOXMUS on the TV first" when there is none. The result ("Playing on Test TV", or the TV's own failure text) is shown as a message. The button is not drawn on the TV layout.
- **Cost of a waiting TV:** none worth naming. The poll waits on the event loop and holds no worker thread, is not counted as a viewer in Activity, and does not pause background work the way a Direct Play does. Nothing is written to the database; listeners and requests live in memory and are forgotten on a restart. An open poll answers at once when the server is told to stop, so restarts are as quick as before.
- **Limits of this first version:** the TV must have MOXMUS open (a TV that is off or in another app is not listed); only `play` is used, though the request shape already carries pause / seek / stop for later; at most 20 listening devices per account. It needs a player app that listens (Android player 2.10.0 or later); the Roku channel does not listen yet.
- Tests: new `tests/test_v2910.py`.

## 2.9.9 -- 2026-12-01
**TV film page: no Download button and no "..." menu. Browser and phone: the "Another way to watch" list matches the theme.** Web app (`app/static/app.js`, `app/static/style.css`). **No schema change (stays 16).** No new Android or Roku build is needed.

Asked for on a TV on 2026-12-01: "On the TV app I don't think we need the download and 3 dots menu."

- On the TV layout a film page now has Resume, Play from start, Mark watched (and Next for an episode), with "Another way to watch" above them when there is another copy. The Download button and the "..." button are not drawn there.
- **What was in "...", so it is clear what the TV no longer offers:** for admins only, Fix match, Accept suggestion, Match looks right, Home rows, + Tag, Artwork settings, Download file, a link to TMDB, and File info. None of these had another route with the remote. All of them are still there in a browser and on the phone.
- Browser and phone keep both buttons.
- **"Another way to watch" in the browser and on the phone** (asked for the same afternoon: "fix the other way to watch dropdown back ground to match the theme"). It was the browser's own drop-down, whose opened list is drawn by the browser and ignores the site's look. It is now the site's own menu: a see-through button naming the copy that is open, and the same frosted panel as the "..." menu and the profile menu, with one row per copy and a tick on the open one. Click or Enter opens it; the arrow keys move; Esc or a click elsewhere closes it; a copy on a share that is offline is shown dimmed and cannot be chosen. On a phone it opens as a sheet at the bottom, like the "..." menu.
- Tests: new `tests/test_v299.py`; `test_v293.py`, `test_v296.py` and `test_v298.py` follow the new control. Not yet looked at on a TV or a phone.

## 2.9.8 -- 2026-12-01
**Film page buttons are see-through in the browser and on the phone too, like on the TV.** Web app styling only (`app/static/style.css`). **No schema change (stays 16).** No new Android or Roku build is needed; the phone app shows this page, so it gets the new look from the server.

Asked for on 2026-12-01 after the TV got see-through buttons in 2.9.7: "Lets make the buttons on the UI transparent like the app".

- **Which buttons.** On a film, show or album page: Resume / Play, Play from start, Mark watched, Download, Next, the "..." button, and the "Another way to watch" list. They are a light dark tint over a blur of the artwork behind them, with a thin light edge and white text with a soft shadow. Resume / Play is a shade brighter than the rest; it is no longer solid purple on these pages.
- **Hover and keyboard.** A button brightens under the pointer, and keyboard focus draws a white outline around it.
- **Not changed:** buttons everywhere else (Settings, dialogs, the library pages, the player), which sit on a plain background where see-through would not show anything; the TV layout, which keeps its own rules from 2.9.7.
- On a browser without the blur the buttons are simply see-through without it.
- Tests: new `tests/test_v298.py`. Looked at in a desktop browser before it was written into the stylesheet; not yet on a phone.

## 2.9.7 -- 2026-12-01
**TV film page: the buttons stay on one row and are see-through.** TV layout only (`app/static/tv-plex.css`). **No schema change (stays 16).** No new Android or Roku build is needed.

Asked for on a TV on 2026-12-01: "can we make the 3 dots button fit it with the buttons on the same row. I would also like the buttons to be more transparent depending on the movie background but still transparents".

- **One row.** Resume, Play from start, Mark watched, Download and the "..." button are on a single line. The "..." button used to drop to a second line under Resume because every button had the same minimum width; it is a small square now, the row no longer wraps, and with five buttons the longest label shortens with an ellipsis rather than pushing one off the row.
- **See-through buttons.** Each button is a light dark tint over a blur of the artwork behind it, with a thin light edge and white text with a soft shadow, so its colour follows the film's backdrop. Resume is a shade brighter than the others. The "Another way to watch" buttons get the same look.
- **Focus is unchanged:** the focused button is still solid white with dark text, so it stays the clearest thing on the page.
- The "Another way to watch" label and "Now: ..." are larger (they were hard to read from a sofa).
- On a TV whose browser part does not support the blur, the buttons are simply see-through without it.
- Tests: new `tests/test_v297.py`. Looked at in a desktop browser switched to the TV layout; not yet on a TV.

## 2.9.6 -- 2026-12-01
**On a TV the other copies of a film can be chosen with the remote, and a TV on another part of the network is recognised as being on the server's network.** Web app (`app/static/app.js`) and server (`app/samenet.py`). **No schema change (stays 16).** No new Android or Roku build is needed.

Both were reported from a TV on 2026-12-01, an hour after 2.9.3 and 2.9.5 went in.

- **"Another way to watch" could be seen but not selected.** The list was a drop-down, and the remote's focus on a film page moves between rows of buttons; a drop-down is in none of them. Up from Resume left the film page and showed Home instead. On the TV layout the other copies are now buttons in a row of their own directly above Resume / Play: one per copy, saying what it is and where ("4K · HEVC · 6.4 Mbps · 4.3 GB — Primary Server"), with the one that is open named next to them. Up from Resume reaches the row, OK opens that copy, and a copy on a share that is offline is shown but cannot be chosen. Desktop and phone keep the drop-down.
- **The same-network check only knew one VLAN.** It compared the first 64 bits of an IPv6 address, which is one VLAN. The TV sits on another VLAN behind the same router, so it has another /64 of the same prefix, and the server answered "not on my network": the app's LAN route (player 2.9.10) never engaged, and a browser there would not have got the hint. The check now compares the /56, the usual size of the prefix a router is given. `same_network_v6_prefix` (48 to 64) changes it; 64 is the old behaviour. IPv4 is unchanged (the same address).
- Not changed: the server still knows only the public address it was itself seen from, so a device that arrives over IPv4 while the server was seen over IPv6 (or the other way round) is not recognised.
- Tests: new `tests/test_v296.py` (31 checks: the prefix rule and its setting; the TV row and the unchanged desktop list, run under node; the focus zone it relies on). Not tried on a TV yet.

## 2.9.5 -- 2026-12-01
**On the server's own network but connected the long way round? The page now says so and offers the direct address.** Server (new `app/samenet.py`, `app/server.py`) and the web app. **No schema change (stays 16).** No new Android or Roku build is needed.

Seen on 2026-12-01: a 4K film buffered in a browser on the same network as the server, because the page had been opened through the public name. The video went out to the proxy service on the internet and back in at about 5 Mbps; the server's LAN address gave 57 MB/s.

- **How the server knows.** Every 6 hours it asks its own public address which address it appears to come from (`/api/whoami-ip`, which answers only a one-time code the server itself made up, and 404 otherwise). That is the public address of the network the server is in. No outside "what is my address" service is used, and nothing is asked when no https public address is set.
- **Who gets the hint.** A signed-in viewer who arrives through the trusted proxy from that same public address (IPv4: the same address; IPv6: the same /64). Someone connected straight to the server, or coming from anywhere else, gets nothing.
- **What they see.** A small bar: "You are on the same network as this server. Opening it directly is faster and avoids buffering on 4K. You sign in once more there." with a button that opens the LAN address in a new tab, and "Not now", which hides it for 30 days in that browser. It is not shown in the Android app or in TV mode.
- **Limits.** A page loaded over https cannot test the LAN address first, so on a network that is behind the same public address but cannot reach the server (a guest network, for example) the link will not load. The LAN address is plain http and has its own sign-in. A viewer on IPv6 when the server only saw its own IPv4 address (or the other way round) gets no hint.
- **To turn it off:** set `same_network_hint` to `0` (settings table). API: `GET /api/same-network` → `{"same": true, "url": "http://…"}` or `{"same": false}`.
- Tests: new `tests/test_v295.py` (44 checks: the self check and its one-time code, what is and is not recorded, IPv4 and IPv6 matching, every case of the hint, the routes, the page).

## 2.9.4 -- 2026-12-01
**A switch for "play from the faster share", and playback no longer waits on a share that has stopped answering.** Server (`app/server.py`) and the web app. **No schema change (stays 16).** No new Android or Roku build is needed.

- **Settings > Libraries: Play from the faster share.** The 2.9.3 rule now has its switch (on by default), shown when the server has more than one share. Next to it are the measured speeds, for example "Secondary Server: 260 MB/s · fast · Primary Server: 44 MB/s · medium". Turned off, the order of the libraries decides again. API: `GET` / `PUT /api/settings/playback-source` (admins).
- **A share that has stopped answering is refused at once.** When the health check has marked a library's share as not answering, a request to play a title on it (Direct Play or a transcode) now gets a 503 with "The share that holds this title is not answering right now. Try again in a minute." straight away. Before, the request went on to look for the file on that share and could wait for minutes, each one holding one of the server's worker threads; on 2026-12-01 32 threads were waiting like that. Shares that are online, slow or offline behave as before.
- **Fixed a test, not the product:** `tests/test_v20.py` expected the offline-download job to be encoded on the CPU, so it failed on every machine with a working GPU encoder (and passed in CI, which has none). It accepts any of the encoders now. The same run shows offline downloads encoding with NVENC on a real NVIDIA card, which had not been recorded as tried.
- Not in this release: the web player still reports a 503 like any other network error (it retries, then says it cannot reach the server) instead of showing the reason; nothing switches to the copy on the other share by itself when one share stops answering mid-play.
- Tests: new `tests/test_v294.py` (25 checks). With the fix above the full suite passes on the development machine for the first time.

## 2.9.3 -- 2026-12-01
**A title that is on two shares is shown and played from the faster share, and the other copies are listed as other ways to watch.** Server (`app/sharehealth.py`, `app/titles.py`, `app/server.py`) and the web app. **No schema change (stays 16).** No new Android or Roku build is needed for the first part.

Seen on 2026-12-01: 1,987 of 1,989 films were on both shares at the same quality, and every one played from the share listed first in Settings, which was the slow one (about 38 MB/s through a router, against about 490 MB/s for the other).

- **The server measures each share.** Every 30 minutes, and only while nobody is streaming, it reads 16 MB from the middle of one large film on each share and times it. The figure is smoothed and remembered across restarts. Fast is 100 MB/s or more (a local folder counts as fast), slow is under 20 MB/s, anything else or not yet measured is in between; a share that is answering slowly right now drops one step.
- **The faster share wins.** Wherever one entry is picked for a title that is in several libraries (Home, library pages, search, Continue watching, the fallback when a share is offline), the order is now: a share that is up, then the faster share, then the admin's library order, then the better file. Two shares in the same speed step are still decided by the library order, so nothing flips on a small difference. The same rule picks which of two mirrored libraries leads on Home.
- **Other ways to watch.** The details page lists every copy of the title: resolution, codec, bitrate, size, which share and library it is on, and "fastest" / "slower connection" / "offline". Choosing one opens that copy. When you are on a copy that is not the preferred one, there is a link to switch. The item answer has a new `ways` list; `versions` and `copies` are unchanged.
- **To turn it off:** set `prefer_fast_share` to `0` (settings table); the admin's library order alone decides again. There is no switch for it in Settings yet.
- **Not in this release:** the Android player and the Roku channel pick up the new default copy (they ask the server for lists) but do not show the list of other copies; copies on a shared server are not in the list; a 4K copy on the slower share does not beat a 1080p copy on the faster one (it is listed as another way to watch).
- Tests: new `tests/test_v293.py` (43 checks: speed steps, smoothing and persistence, a real file read, the probe's quiet / due / offline rules, the ranking in seven situations, the `ways` list, the page text under node).

## 2.9.2 -- 2026-12-01
**Direct Play is no longer slowed by the server's own background check, and that check now shows in the UI.** Server (`app/preload.py`, `app/server.py`) and the web app. **No schema change (stays 16).** No new Android or Roku build is needed.

Reported on 2026-12-01 from a TV: a 4K film opened in Direct Play and spun for about 3.5 minutes, and nothing in the UI showed that the server was busy. The share was slow to answer at that moment; the server's HDR check of 4K films (which reads frames of one film after another off the same share) kept running through all of it.

- **An open Direct Play request holds background work.** Direct Play used to hold it for 20 seconds, renewed as video data flowed. A request still waiting for the share sends no data, so the hold ran out and the HDR check went back to the share. The hold now lasts for as long as the request is open (and has made progress in the last 5 minutes), and ends the moment the response has been read or the viewer leaves.
- **The HDR check waits for a quiet server.** It only runs when nobody has streamed for 3 minutes (a restart counts as activity), and checks one film every 10 seconds instead of going again 0.6 seconds after the last.
- **It shows in the UI.** `/api/activity` has a new `background` list. Admins see "Checking 4K films for HDR — 1,191 / 1,345" in the top indicator when nothing else is running, with "paused while something is playing" or "resumes in 2 min" when it is not running, and Settings > Scans has a Background check panel. It never makes the page poll faster.
- **Not in this release:** why the share stalled and what held the server's worker threads during it (not established), failing fast on a share already marked as not responding, and a review of how many 4K films the check classifies as SDR.
- Tests: new `tests/test_v292.py` (42 checks: the hold with a request that sends nothing for two minutes, the file route end to end with a real file, the quiet and pacing rules, the activity answer, the UI text under node).

## 2.9.1 -- 2026-12-01
**Web player: seeking back works at once, and a stream that restarts mid-film lands in the right place.** Server (`app/server.py`, `app/transcode.py`) and the web app (`app/static/app.js`). **No schema change (stays 16).** No new Android or Roku build is needed, and nothing changes for them.

Reported on 2026-12-01: skipping forward worked; going back showed a network error first and was slower.

- **What was wrong.** Since 2.6.9 the playlist of a stream that starts mid-film lists segments from the playhead on (the Android player needs that). The web player was still written for a list of the whole film. Two things followed:
  - **Seeking back** asked for a segment before the point ffmpeg was running from. The server treats that as a stray request (the 2.6.7 rule) and refused it. The player showed a network error, retried, and only got a picture back by starting a new stream at a lower quality (at once from 4K; after 15 seconds of retries from 1080p since 2.8.8).
  - **That new stream, and every Resume, started in the wrong place.** The player's clock began at 0 at the playhead while it asked to start at the film position, so it jumped ahead by the same amount again, or to the end of the film. The seek bar and the saved position were measured from the playhead too.
- **Now.** The web player asks for the playlist with `full=1`; the server then lists every segment from the beginning while ffmpeg still starts at the playhead. The player's clock is the film's clock again, as in direct play: Resume, the seek bar, the saved position and subtitles all use it. On such a stream the server treats a request for an earlier segment as what it is, a seek back, and restarts ffmpeg there.
- **Unchanged:** playlists without `full=1` (Android player, Roku, shared-server streams) still start at the playhead and still ignore stray earlier requests. Titles from a shared server in the web player are not changed by this release and can still restart in the wrong place.
- A position saved by the web player while this was wrong can be off; it corrects itself the next time the title is played and saved.
- Tests: new `tests/test_v291.py` (22 checks: the refused segment from the server log, seeks back and forward on both kinds of playlist, the playlist text, the wiring). Not tried in a browser yet.

## 2.9.0 -- 2026-12-01
**Search forgives word endings, word order and small typos.** Server (`app/server.py`, new `app/fuzzy.py`) and one line in the web app. **No schema change (stays 16).** No new Android or Roku build is needed: the apps use the same `/api/search`.

Reported on 2026-12-01: typing "Isolated" found nothing, the film is "The Isolate Thief". Search only matched the exact text typed, anywhere in a title.

- **What still happens first:** the exact search, unchanged, with the same order.
- **What is new:** when a section (movies and videos, shows, albums) has fewer than 5 exact results and at least 3 letters were typed, the closest titles are added after them, up to 20 per section. Every word typed must match some word of the title:
  - another ending of the same word: *isolated* / *isolate*, *thieves* / *thief*, *mandalorians*
  - words in another order, or with words missing: *thief isolate*
  - a small typo, in words of 4 letters or more: *theif*, *matrx*, *braking bad*, *abby road*
  - accents, apostrophes and punctuation: *amelie*, *schindlers*, *spiderman*, *walle*
  - "the", "a", "of" and the like in what you typed never decide a match.
- The search page says "Includes the closest titles to what you typed." when any were added. `/api/search` has a new `closest` field (true / false); everything else in the answer is as before.
- A title on two shares or in 4K and 1080p is still one result, and libraries a user cannot see are still left out.
- Not covered: episode titles and music tracks (exact search only, as before), titles on a shared server, and search inside a single library page.
- Speed: about 0.1 s for 8,000 titles on the development machine; it only runs when the exact search finds little.
- Tests: new `tests/test_v290.py` (41 checks: the scoring, and `/api/search` on a small library).

## 2.8.10 -- 2026-12-01
**Web player: a connection too slow for the quality now steps down by itself.** Web app only (`app/static/app.js`); no server-side change. **No schema change (stays 16).** No new Android or Roku build is needed. 2.8.10 is the last 2.8.x release; the next server version is 2.9.0.

Seen on 2026-12-01: a 4K title played through the public address (about 5 Mbps on that path, the stream needs about 25) buffered in and out for as long as it played. The player only stepped down on errors, never on a link that was merely slow.

- **The rule.** Three stalls, or 8 seconds of stalling, inside a minute of play move the stream to a lower quality at the same position, with a short "Slow connection, switching to …" note.
- **Which quality.** The best one the measured download speed can carry, using 70% of it (at 5 Mbps: 480p; 720p needs about 6). With no measurement yet (fewer than 5 segments), one step down. Direct play and remux move to a standard transcode by the same rule.
- **What does not count.** Stalls in the first 8 seconds after a start or a seek, buffering caused by seeking, a paused player, and anything while the 2.8.8 network recovery is waiting. No second switch within 20 seconds.
- **Your choice wins.** A quality picked by hand during a playback is not changed for the rest of it. An automatic step is not saved as the quality setting, so the next title starts at your usual quality.
- **Not in this release:** stepping back up when the connection improves, and any change to the Android player or the Roku channel.
- Tests: new `tests/test_v2810.py` (47 checks; runs the rule on 22 cases and the whole stall, switch, cool-down, second step sequence under node with a fake player). Not tried in a browser on a slow link yet.

## 2.8.9 -- 2026-12-01
**Seeking no longer blocks a stream for 45 seconds, and a blocked restart no longer pushes a GPU stream onto the CPU.** Server only (`app/transcode.py`). **No schema change (stays 16).** No web, Android or Roku change.

Found during testing on 2026-12-01 while testing 2.8.8: a 4K title was seeked twice, closed and reopened inside a minute. The reopen waited about 80 seconds and then played on the CPU instead of the Arc.

- **The restart rate limit counted seeks.** Since 2.6.5, three ffmpeg starts with no segment yet inside 60 seconds block further starts for 45 seconds; it is there to stop a loop on a file that cannot be converted. But every start has no segment at the moment it is made, so three seeks in a minute, or two seeks then close and Resume, tripped it. Now only starts on the same spot count: a start more than 5 segments (10 seconds) away from the last one is a seek and begins a new count. A real loop restarts on the same spot and is caught as before, across close and reopen too.
- **The GPU stall watchdog ran while restarts were blocked.** After 20 seconds with no output it moves the stream to the next stage and restarts ffmpeg. With restarts blocked nothing was restarted, the clock was not reset, and the next pass blamed the next stage as well: full GPU to CPU decode + GPU encode to CPU in the same millisecond, kept for that stream for 30 minutes. The watchdog now waits until restarts are allowed again.
- Not changed: the limits themselves (3 starts, 60 s window, 45 s cool-down, 20 s stall), the 30-minute memory of a stage that failed, and the 2.6.7 rule that keeps a late playhead when a request asks for the beginning.
- Not explained: why the GPU run that started at the beginning of that film made no segment in 20 seconds (its ffmpeg log was empty). With this release that start is replaced at once by the one at the resume position, so it no longer matters for this case.
- Tests: new `tests/test_v289.py` (19 checks: the exact sequence from the server log, the same-spot loop, the 5-segment edge, close and reopen, ageing out, and the watchdog with and without a block).

## 2.8.8 -- 2026-12-01
**Web player: a network error no longer retries for ever, and closing the tab keeps your place.** Web app only (`app/static/app.js`); no server-side change. **No schema change (stays 16).** No new Android or Roku build is needed.

- **Network errors back off, then step down, then stop.** A fatal network error from the HLS player used to reload at once, every time, with no limit, and never tried a lighter stream (only 2K / 4K stepped down). Now the player waits 1, 2, 4 and 8 seconds between reloads; a segment that loads resets the count. If all four fail it starts one new stream a quality lower at the same position (the same quality again when there is none lower) and gives that stream its own four tries. If that fails too it stops loading, pauses and says "Cannot reach the server. Press play to try again." Play then starts a new stream where it stopped. The step down is not saved as your quality choice.
- **Offline waits.** When the browser reports no connection the player does not count retries; it says so and carries on by itself when the connection is back.
- **Closing the tab saves the position.** The save on leaving the page was a plain request, which browsers drop when the tab closes, so the last seconds (up to 10) were lost. It is now a keepalive request, sent on `beforeunload` and `pagehide`, and also when the page is hidden (phones often fire neither of the first two).
- **Closing the tab stops the transcode.** `pagehide` also tells the server to stop this browser's stream of the title, so ffmpeg does not run on until the 90-second idle timeout. A page kept in the back/forward cache is left alone.
- Not changed: remux and direct play fall back as before, 2K / 4K step down as before, Safari's built-in HLS has no retry rule of its own, and media (decode) errors still call `recoverMediaError`.
- Tests: new `tests/test_v288.py` (46 checks; runs the retry rule and the whole retry / step down / stop / play again sequence under node with a fake player). Not tried in a browser against a real network failure yet.

## 2.8.7 -- 2026-12-01
**Phone mini player: the title is readable, and the controls are on their own row.** The in-app music bar (web UI in the Android WebView) used to put cover art, title, previous, play, next, mute, the volume popover and close all on one row, so the title shrank to a letter or two on a phone. Phones and small tablets (max-width 820px) now use three rows: art, title/artist and close; elapsed time, seek bar and duration; then previous, play and next, evenly centred, with the volume popover on the right. Mute, the equalizer, add-to-playlist and the visualizer stay in the full now-playing screen. Desktop and TV layouts are unchanged. Next stays enabled when the queue has a following track. **No schema change (stays 16).** No new Android or Roku build is needed; a server update is enough for the phone app. Tests: `tests/test_v287.py`.

## 2.8.6 -- 2026-11-30
**Web player: English-only Subtitles menu, and Play from start really starts at the beginning.** Web app only (`app/static/app.js`); no server-side change. **No schema change (stays 16).** No new Android or Roku build is needed.

- **Subtitles menu lists English tracks only**, the same rule as the Android player 2.9.7 and the Roku channel. A 4K rip can carry 40 tracks. The language code decides (`en`, `eng`, `en-US`); a track with no code is judged by its label ("English", "English SDH", "Movie.en"); a sidecar file with no name at all is kept. SDH, forced and picture-based (PGS) English tracks count. Off is always there, the track that is on now stays listed so it can be turned off, and a title with no English track lists every track instead of an empty menu. A non-English track saved from an earlier version keeps playing.
- **Only the listed text tracks are prefetched** when a title opens (it used to be the first two tracks in the file, whatever their language).
- **Play from start.** The button asked for `start=0`, but a transcode or remux of the same title and quality that was still alive on the server for this browser was reused, and the server keeps a running stream's playhead when it is asked for 0 (the 2.6.7 rule that protects playlist reloads). That happened when the earlier stop never arrived: a closed tab, a dropped connection. The web player now ends its own stream for the title first (waiting at most 1.5 s), so the request that follows is a new stream at 0. Resume is unchanged. Titles played from a shared server are unchanged.
- Tests: `tests/test_v286.py` (runs the menu rule under `node`).

## 2.8.5 -- 2026-11-30
**New name and logo: MOXMUS (Movie and Music Sharing).** The web app, emails, install scripts and docs say MOXMUS, and the logo, favicons and PWA icons are new. No schema change (stays 16) and no behaviour change. Protocol names are unchanged so older apps and paired servers keep working: `X-Movinite-*` headers, `_movinite._tcp`, `/.well-known/movinite.json`, User-Agent checks and the Gmail paste address. A server name still set to the old default "Movinite" is shown as MOXMUS; sessions made for "Movinite Settings" stay valid; `.nfo` files marked "written by Movinite" are still treated as ours.

## 2.8.4 -- 2026-11-29
Mid-title HEVC remux start is mapped through the keyframe list. A remux playlist path that cleared `bounds` and then used a segment-sized `start=` as a keyframe index could raise `IndexError`. 2.8.4 maps that start through the list and clamps it. **No schema change (stays 16).** Tests: `tests/test_v284.py` (and earlier remux tests still pass).


## 2.8.3 -- 2026-11-29 (staged, not installed, not pushed)
**Accurate mid-title transcode seek.** A resume or quality switch sent `start=` as a segment index, and ffmpeg was started with a single input `-ss t0`. Input seeks snap to the previous keyframe, often 8-10 s early on a 4K film, so the first frame was earlier than `t0` while `-output_ts_offset` and mid-title VTT `offset_ms` still used `t0`. On a player whose clock is stream-relative (the Roku), captions then appeared 8-10 s early. The transcode command now does a hybrid seek: input `-ss t0-20` (or 0) plus an accurate output `-ss` so the first encoded frame is exactly `t0`. Title-time HLS timestamps are unchanged, so Android and the web player stay in sync. Remux is unchanged and still cuts only at probed keyframes. **No schema change (stays 16).** Tests: `tests/test_v283.py`; `tests/test_green_subs261.py` updated. Optional for Roku 1.0.2, which also sets `offset_ms` from the HLS start rather than the resume second.

## 2.8.2 -- 2026-11-29 (installed 7:28-7:30 PM MST)
Web Play from start (`fromStart`), and auto-align a sidecar subtitle to the soundtrack on first request (cache under `data/subsync/`; low-confidence alignments are not applied). **No schema change (stays 16).** Installed on both servers with t426u / t427u. Tests: `tests/test_v282.py`.

## 2.8.1 -- 2026-11-29 (staged, not installed, not pushed)
**Captions: drop release-group ads, and line up sidecar/embedded VTT with a mid-title stream.** A Joker (2019) session on the GPU (native-2.9.0, 1080p transcode starting at 22:50) showed a YTS.LT watermark ("Download more movies for free from YTS.LT") because the default text track is the sidecar `.srt` (cues at whole-movie times, including YTS/YIFY/OpenSubtitles ads). Serving a VTT now strips those ad cues. `?offset_ms=` shifts remaining cues so they match a transcode or remux that started mid-title (the web player also adds the stream start to `currentTime` when painting cues). The Subtitles list marks a preferred text track (embedded English, then any embedded text, then a sidecar); image/PGS tracks stay in the menu but are not auto-preferred. **No schema change (stays 16).** Player 2.9.1 applies the same stream-clock shift on the device, so timing is fixed even before this server is installed; ad cleanup needs 2.8.1.

## 2.8.0 -- 2026-11-29 (staged, not installed, not pushed)
Fix: resuming (or switching quality into) an H.264 **remux** starts where the viewer was. **No schema change (stays 16).** Optional for the player 2.8.10 fix, which is client-only.

- **Cause.** Clients send `start=` as floor(position / 2 s). An H.264 remux is cut at probed keyframes (3 s or more apart, uneven), and `hls_playlist` used that number as an index into those cuts, so a resume at 7:00 (`start=210`) began at the 210th cut, usually many minutes late. HEVC transcodes and remuxes use even 2 s segments and were not affected.
- **Fix.** New `transcode.bounds_index(bounds, seconds)`; for a bounded remux the playlist maps `start * SEG` seconds to the cut that holds it, and the playlist lists from there. The listed length still equals the title length minus that cut's start, which the player 2.8.10 uses to find where its stream begins.
- Tests: `tests/test_v280.py`.

## 2.7.10 -- 2026-11-29 (staged, not installed, not pushed)
A 4K (2160p) transcode tier for high-resolution phones. **No schema change (stays 16).** The tier itself has existed since 1.5.3 (hardware encode only); what changes is who is allowed to use it.

- **Soft level 2.** A player may send `soft=2` (item detail, HLS and shared-play requests). A touch device whose panel is at least 3000 px long (S24 Ultra: 3120) and whose decoder reports 4K now gets the 2160p cap. `soft=1` (the web player, player 2.8.7 and older) and a missing flag behave exactly as in 2.7.9 (phones top out at 2K). The web player sends `soft=2` itself only where its decoder probe says 4K HEVC is smooth.
- **Where it is offered.** Only with a hardware encoder (the CPU-only VM never lists 2K or 4K, and refuses a 2160p request with a 409), only when the file is at least 2160p, never above a share's max quality or Mbit/s limit.
- **At most 2 at once.** New setting `max_4k_transcodes` (default 2, 1 to 8). A further 2160p request starts at 1440p, keeping HEVC; a viewer's own running 4K stream is not counted, so reloads and quality switches are safe. Item detail has `playback.fourk` = `{max_streams, active, busy}` so a player can say so.
- **Shares.** A share capped below the request keeps HEVC where the lower tier has it (a 4K phone on a 1440p share gets 2K HEVC, not 2K H.264).
- Benchmark (Arc A310, hevc_vaapi, 4K source scaled to 3840x2160, 30 s, output to nothing): 16 Mbit/s HEVC 4.7x real time, 25 Mbit/s H.264 4.6x, 10 Mbit/s HEVC 4.6x; 2 at once 4.2x each, 3 at once 2.8x each (2K HEVC for reference: 7.1x).
- Tests: `tests/test_v2710.py`.

## 2.7.9 -- 2026-11-29 (staged, not installed, not pushed)
Fix: shared 2K/4K HEVC streams no longer stutter. A shared segment request is now read from the file name, not from every digit in it. **No schema change (stays 16).**

- **Cause.** `fed.play_part()` built the segment number from all the digits of the name. `seg232.m4s` became 2324 (the `4` in `m4s` was kept), `seg0.m4s` became 4, `seg50.m4s` 504. Every shared HEVC fMP4 stream (a transcode at 2K/4K, or a remux of an HEVC file) therefore asked this server for segments ten times too far ahead: ffmpeg was restarted far into the file, the video card fell back to the CPU, and a resume of about 9 minutes or more went past the end of the title (404, then the player stepped down to 1080p). MPEG-TS names (`seg232.ts`) were never affected. The bug is old; it only showed once the native player began choosing HEVC fMP4 for shared plays.
- **Fix.** New `fed.parse_part_name()`: `seg<N>.m4s` / `seg<N>.ts` give N, `init.mp4` / `init<N>.mp4` are the init segment, anything else is a 404. No other digit-joining parse exists in the code (local HLS routes take the number from the URL path; `guard.py` and `transcode.py` read file stems only).
- **Journal warning.** A segment request more than 15 segments (30 s) from where the stream is logs `shared play <id>: segment N requested but the stream is at M (start S): a seek, or a numbering fault` (at most once per stream per 10 s; never on a stream's first request).
- **Less noise.** A segment request no longer re-kicks a live encode, which wrote a `keeping start at X instead of 0` line for every segment.
- Tests: `tests/test_v279.py` (name parsing, `.m4s` and `.ts`, a start at 232, a fresh start at 0, a late resume, init segments, the warning, and a real-ffmpeg HEVC fMP4 play over local HTTP where `last_req` rises by 1 per segment). The exact-version assertions in `test_v277` and `test_v278` were relaxed to "or later".

## 2.7.8 -- 2026-11-29 (staged, not installed, not pushed)
Shared HLS resumes start the encoder at the saved position. In 2.7.7, a shared playlist always kicked off ffmpeg at segment 0 and listed the whole film from the start, so the native player (2.8.2) then sought to the saved time and the sharer restarted a 2K HEVC encode mid-file. On the Arc A310 that mid-file VAAPI start produced no segment within 20s, so the stream rate-limited and stepped down.

- `GET /api/fed/play/{ticket}/index.m3u8?start=` is honored: kickoff uses that segment, and the VOD playlist lists from there (no earlier segments).
- The viewing server keeps the original query string (including `start=`) on the shared-HLS redirect or proxy URL.
- No schema change (stays 16). Tests: `tests/test_v278.py`.

## 2.7.7 -- 2026-11-29
Shared plays show up in Activity on the viewing server, and live inbound streams show up in Activity > Now on the sharing server. **No schema change (stays 16).** Staged only; not installed.

- **Viewing server: a shared play is recorded.** Starting a title from another Movinite server now writes a `play_start` event and an Activity > Now row on this server (the one the phone is signed into). Progress heartbeats keep that row alive, and a stop or idle timeout ends it. Before 2.7.7 the request guard only recognised `/api/items/<positive-id>/...`, so `/api/items/-N/progress` and the shared HLS path never reached Activity, and `start_remote_play` itself did not record a play.
- **Shared titles resolve for Activity.** `item_brief` looks up a negative id in `remote_items`. A user who is limited to some local libraries is not blocked from a shared title just because its `library_id` is negative; access is still the usual shared-library check.
- **Sharing server: Now lists inbound streams.** `GET /api/admin/activity/now` and the Settings dashboard `now_playing` list include live `peer_streams` (the person, the shared server, the title, the quality, and a `jti`). History already recorded `share_play` when the ticket was issued; that is unchanged.
- **Stop from Activity > Now.** `POST /api/admin/activity/stop` accepts `{jti}` to end an inbound shared stream, as well as the existing `{user_id, item_id}` for a local play.


## 2.7.6 -- 2026-11-29
Server support for the new **Movinite Settings** admin phone app. **No schema change (stays 16).** Admins only. Full contract: `API-2.7.6.md`.

- **Hand-off sign-in.** `POST /api/handoff/start {device_id}` (admin, signed in on the player app) gives a one-time 12-character code, valid 120 s, tied to that phone's `device_id`. `POST /api/handoff/redeem {code, device_id, device_name}` returns `{token, user, server_name, server_version}`. A wrong, reused, expired or other-device code is refused (a wrong device uses the code up); a non-admin gets 403; failures share the sign-in limit (10 per 5 min per address). Codes live in memory as hashes.
- **Long-lived, revocable device token.** The token is a normal session named "Movinite Settings · <phone>", listed in `GET /api/me/sessions` (`kind: settings_app`) and revocable from the player app. It lasts 180 days (`MS_DEVICE_TOKEN_DAYS`) and slides forward on use; other sessions stay at 30 days.
- **`GET /api/settings/dashboard`.** One admin call for the home screen: version, uptime, CPU, memory, disks, transcode hardware, now playing, library counts and scans, the latest 15 activity rows, pending invites and share codes, shared servers' status (no addresses), playback problems in the last 24 h, the alert cursor.
- **Self-hosted alerts (no Firebase).** `POST/DELETE /api/push/register`, `GET /api/push/devices`, `GET /api/push/events?since=<cursor>` (poll) and `GET /api/push/stream` (SSE with `Last-Event-ID`). Kinds: `peer_down`, `transcode_failed`, `playback_problem`, `share_request`, `user_signup`, `disk_low`, `update_available` (only when `update_feed_url` is set), `server_started`. Repeats are held back (e.g. one `peer_down` per server per 30 min; two missed checks in a row to count as down). Events are kept in `data/push-events.jsonl` (newest 1000), devices in `data/push-devices.json` (0600). FCM and UnifiedPush registrations are accepted and stored; a sender can be plugged into `push.TRANSPORTS` later.
- **Fixed: the per-library guard ignored Bearer tokens.** `app/guard.py` only read the session cookie, so a Roku or app client using `Authorization: Bearer` / `X-Movinite-Session` skipped the library restriction and Now Playing. It now reads every token source.
- Checked: all 44 parameter-less `GET /api/*` routes answer Bearer, `X-Movinite-Session` and the cookie with the same status.
- Known gaps (see API-2.7.6.md): Gmail OAuth callback needs a browser cookie (use the paste route), Poster Sounds are browser-only, FCM/UnifiedPush do not send yet, no public update feed.
- Tests: new `tests/test_v276.py` (73 checks: hand-off rules, token lifetime and revoke, dashboard, register/poll/SSE/unregister, producers, guard with Bearer, Bearer parity, rate limit).

## 2.7.5 -- 2026-11-29
Captions on shared titles, and a clearer pinch-to-zoom. Found when shared Aladdin had no captions on the phone. **No schema change (stays 16).** Install on BOTH servers: the sharing server sends the track list and the WebVTT, and the viewing server shows them. With only one side on 2.7.5 shared titles simply have no captions, as in 2.7.4.

- **Fixed: no subtitles on any shared title.** The viewing server hard-coded an empty subtitle list for a shared title (since 2.7.0), so the Subtitles menu was never shown and no caption file was ever requested. Nothing was wrong with the files, the network or CORS; there was just no code. The GPU log for the test window shows 2K Aladdin transcodes run with `-sn` (no burn-in) and no subtitle request of any kind.
- **The track list now travels with the play offer.** The sharing server lists the title's tracks (sidecar .srt/.ass files first, then the embedded ones: text tracks, and image tracks such as PGS and VobSub marked "(PGS)"), the viewing server checks the list (well-formed keys only, short strings, at most 64) and shows the usual Subtitles menu.
- **Text tracks (SRT, ASS, embedded text) come through a signed call, like cast photos.** New `GET /api/fed/items/<id>/subs/<key>.vtt` (signed by the viewing server, only for libraries shared with it for streaming, only keys the title really has). The viewing server fetches the track once, keeps it for a week in `data/peer-subs/`, and serves it to the browser from its own address with its own sign-in, so the browser never asks the other server and there is no cross-origin question. A track still being made answers 202 and the player retries, as for local titles. A miss is remembered for a minute.
- **Image tracks (PGS / VobSub) are burned into the picture, as on local titles.** The viewing server forwards the chosen stream (`burn`) in the play ticket; the sharing server checks that the title has that image stream and that the share allows transcoding, turns an Original (remux) request into a transcode, and burns the track in (VAAPI or CPU, same chain as for its own viewers). A share that does not allow transcoding refuses it with a clear message (409).
- **Aladdin (2019) has only PGS tracks (7 languages), so its captions are burned in: pick one and the stream restarts as a transcode.** Aladdin (1992) has one English SRT (soft captions, instant after the first conversion) plus 7 unnamed PGS tracks. 10,000 B.C. has no subtitle tracks and no sidecar file in the scan, so there is nothing to show for it on either server (the same as when played locally); add a .srt next to the file and rescan.
- **Pinch to zoom (Fit / Fill) is unchanged in how it works and now says what it did.** Checked for Aladdin (2019): the pinch code does not depend on the title, nothing sits above the pinch layer (the captions, the shared-server numbers and the controls all ignore touches), and the 2K picture is 2560x1440 (a 16:9 frame; the film's 2.39:1 black bars are part of the picture). Fill covers the screen with that frame; a pinch now shows "Fill: the picture covers the screen", "Fit: the whole picture", or "This picture already fills the screen" when the shape already matches. A real "crop the black bars" zoom needs the bars measured (crop detection); proposed for a later release.
- Tests: new `tests/test_v275.py` (track list, offer, signed WebVTT and grant checks, ticket burn rules, viewing-server cache and limits); `tests/test_v271_ui.py` now also checks the Subtitles menu of a shared title, the cue text over the shared video, that the browser asked only this server, the track kept in `data/peer-subs`, the burn index in the ticket, and a pinch on a shared title.
- Moved to 2.7.6: shared downloads, key rotation, approval mode, blocking a person, per-server activity page. Audio-track choice on a shared title is also not offered yet (the sharing server picks the first track).

## 2.7.4 -- 2026-11-29
Device-aware quality for shared titles, HEVC only where a device is known to play it smoothly, and a light stall report for admins. Found when shared Aladdin at 2K / 4K skipped on a phone (Android app 2.8.0, servers 2.7.3) while 1080p was fine. **No schema change (stays 16).** Install on BOTH servers: the quality list is built by the viewing server and the limits are also sent in the ticket to the sharing server. An older sharing server still works (it ignores the new fields).

- **The viewing device's display and decoder limits now apply to the quality list, shared titles included.** 2.7.3 built a shared title's list on the sharing server, which never saw the viewer's screen, so a phone was offered 4K / 2K regardless of its panel. The viewing server now filters the list (and the requested quality) with the device's limits: `disp`, `dec`, `soft`, `hsm`, `nocap`, the same ones local titles already used. A 2340x1080 phone is offered at most 1080p on the strict rule.
- **A phone panel is a soft limit.** A phone-class device (touch, not a TV, not the native player) with a panel of at least 1920 px and a decoder that is smooth at 1440p keeps 2K (never 4K unless its panel is 3000+ px or the quality cap is off). A Samsung S24 Ultra in its default 2340x1080 setting is offered 2K, not just 1080p. Desktop and TV rules are unchanged. The Settings quality-cap switch ("off") still lifts all of it.
- **HEVC 2K / 4K only where it is known to play smoothly.** Before listing an HEVC tier the player checks `MediaCapabilities.decodingInfo` (the result is awaited up to half a second at Play) and `MediaSource.isTypeSupported`. If it is not smooth, the tier is H.264 (MPEG-TS) at the same height. Inside the Android app's WebView (hls.js and MSE, no native player) 2K / 4K are H.264 by default, because HEVC in fragmented MP4 through that WebView is the likeliest reason for the skipping. To try HEVC there anyway: `localStorage.setItem("hevcWebView","on")`.
- **The server enforces the same rule.** A request for `2160p.hevc` from a device that is not known smooth, or whose cap is 2K, is redirected to the allowed quality before the sharing server is asked; the ticket carries the caps so a 2.7.4 sharing server also clamps it.
- **Why a "4K" pick could end up as 2K.** For Aladdin (6.5 Mbit/s source) no 4K ticket ever reached the sharing server, and the sharing server does not lower 4K for that title and grant. The silent step-down that does exist is the rate limit: when a 4K request does not fit the share's Mbit/s limit it is lowered, and it used to drop to H.264 at the same time (a 2K H.264 stream that can be bigger and plainer than the HEVC one). It now keeps HEVC for the lower tier where there is one. The exact cause of one 4K pick coming out as 2K is not proven; the new reports will show it.
- **Stall reports (admins).** The player counts stalls (hls.js `bufferStalledError`, waiting), segment download times and speed, dropped frames and fatal errors, and sends one short report when a stream ends or every minute while it has problems (only when there was something to report, at most one per 8 seconds and 90 per hour per person). It never sends a ticket, URL or path. Settings > System shows "Playback problems": time, person, title, quality, shared or not, device class, WebView or not, stalls, slowest segment, errors. Kept in `data/playback-reports.jsonl` (last 300 shown), not in the database.
- **Quality list follows the device on the details page too.** The details page loaded the item without the device's limits and Play reused it; Play now asks again with the limits.
- **Not in 2.7.4:** a native ExoPlayer hand-off for HEVC tiers on the phone (the app's `playNative` returns "not handled" on phones, so the web player plays). That needs an Android 2.8.1 build.
- Tests: new `tests/test_v274.py` (soft rule, HEVC clamp, step-down keeps HEVC, report storage and limits); `tests/test_v271_ui.py` now also covers a phone-class WebView viewing a shared 4K title (list, ticket profile, HEVC override, 4K request held to 2K), and a stall report appearing in Settings > System (the desktop test browser now reports a 4K screen). `tests/test_v273.py` expects `1440p.hevc` where it expected `1440p`.
- Moved to 2.7.5: shared downloads, key rotation, approval mode, blocking a person, per-server activity page.

## 2.7.3 -- 2026-11-28
Fixes and improvements for sharing, found while testing 2.7.2 on the two real servers. **No schema change (stays 16), no new client needed.** Install on BOTH servers: what a viewer is offered (4K, Original) and the overlay's numbers come from the sharing server, so a server still on 2.7.2 falls back to the old fixed list and no sharing-server numbers.

- **4K (and 2K) now appear for a shared title when the share allows it.** 2.7.2 built the quality list on the viewing server as a fixed 1080p / 720p / 480p, whatever the share, the hardware or the file said, so "Original / 4K" in Edit share (saved correctly) could never show. The sharing server now works out the list for each title (`play` in its item answer) from the share's quality ceiling, whether it has the video card for 2K / 4K, the file, and the rate limit, and the viewing server shows exactly that (refreshed every minute). The ladder is also limited to the file's height, as it is for your own titles.
- **A 4K title no longer silently drops to 2K.** The rate limit (default 20 Mbit/s) was checked against the nominal 25 Mbit/s of the 4K profile, so a 4K request was lowered to 1440p even when allowed. It is now checked against the rate the transcode will really use (capped by the source file).
- **Original (remux) for shared titles.** A web-playable H.264 / HEVC file inside the share's ceiling and rate limit is offered as "Original (remux, no re-encode)": the video is copied untouched, the GPU is not used, and the bitrate is the file's own. Offered once the file's keyframe plan exists (the same plan your own remux uses, built by the idle job). Federation has no raw-file endpoint, so this is the shared equivalent of direct play.
- **Fixed: a shared remux stopped after ~2 seconds ("fragLoadError").** The sharing server listed its playlist in even 2-second pieces while the remux is cut at the file's real keyframes, so the viewer asked for pieces that did not exist. Found by the new browser test; it played the first segment and then fell back to a 360p transcode.
- **Transcodes no longer use much more than the source's bitrate.** Choosing "1080p" on a 2 Mbit/s film re-encoded it at about 4 Mbit/s (nominal 8 Mbit/s scaled by picture height). A transcode below 2K now has its ceiling at about 1.5x the source rate (1.8x for an H.265 / AV1 / VP9 source), with a floor so small files stay watchable (3000 / 1800 / 900 / 500 kbit/s for 1080p / 720p / 480p / 360p) and never above the profile. Applies to your own streams too. 2K / 4K are unchanged.
- **Add a shared library: Accept works.** Pasting a share link and clicking Continue worked, but Accept replied "Paste the share link, or the other server's address and the code" because the page sent the address but not the code and the server ignored the link when an address was present. The server now reads the link whenever it is sent, and the page also sends the code it read.
- **Create share link:** "Copy link" sits beside the link with a gap (it touched the field); link codes now only accept a known quality (a typo can no longer give an unknown ceiling). "Original / 4K" was already in the Max quality list of the dialog (the screenshot showed the selected 1080p).
- **The player overlay on a shared title says so.** It shows "Shared from <server> - <Remux | quality>" and that server's numbers (CPU, RAM, and Encoder: GPU with the card's name, Software (CPU), or Copy for a remux), not the viewing server's. The sharing server reports it at `GET /api/fed/play/<ticket>/status.json` (the stream's ticket is the credential, like the video itself; it starts nothing); the viewing server asks for it with `GET /api/sharing/stream-status/<item id>` (admins, like the status pill). Without the numbers (non-admin viewer, or an older sharing server) the overlay still names the server and quality.
- Tests: new `tests/test_v273.py` (offer, grant ceiling, rate check, bitrate cap, ffmpeg command); `tests/test_v271_ui.py` now also covers 4K / 2K in a shared title's quality list, a shared remux that keeps playing (direct and relayed), Add a shared library by pasted link then Accept, Copy link spacing, and the shared overlay. Pre-existing stale tests (`test_hw152`, `test_v22`, `test_v23`, `test_details`, `test_player1413`) fail the same way on 2.7.2.
- Moved to 2.7.4: shared downloads, key rotation (and 2.7.2's old deferred list: approval mode, blocking a person, per-server activity page).

## 2.7.2 -- 2026-11-28
Three fixes found by using 2.7.1 sharing between the two real (https) servers. **No schema change (stays 16), no new client needed.** Install on both servers: the playback and menu fixes live in the viewer's own server (the one whose web page is open), and the cast photos need the sharing server on 2.7.2 too, so a person on either server gets all three from the other's shared titles.

- **A shared title played from another https server no longer stops at "Network error, retrying".** Between two https servers the browser fetches the playlist and segments straight from the sharing server (a cross-origin request). The web player asked hls.js for credentialed requests (it sends the login cookie), and the sharing server correctly answers play requests with `Access-Control-Allow-Origin: *` (the play ticket in the URL is the credential, no cookie is involved). Browsers refuse that combination, so every playlist request failed and the sharing server was left with a transcode nobody fetched. The player now sends the login cookie only to its own server. Titles on your own server, and relayed streams (plain-http peers, which are same-origin), behave as before.
- **Cast pictures on shared titles.** 2.7.1 sent cast names only. The sharing server now also says which cast members have a picture; the viewing server asks for each one with its signed call (`GET /api/fed/people/<id>/photo`, allowed only for people in titles of libraries shared with that server), keeps it for 30 days in `data/peer-people/`, and shows it through its own address (`/api/sharing/people/<server>/<person>/photo`). Still no person pages or links for shared cast; people without a picture show their initials. An older (2.7.1) sharing server just shows initials.
- **The "..." menu on a shared title no longer opens an empty box.** After 2.7.1 hid Fix match, Home rows, + Tag, Artwork settings, Download file and File info there was nothing left, and the button opened a blank popup. The button is not shown when there is nothing in it (Mark watched and Play are already buttons on the page). Your own titles keep their menu.
- **Why 2.7.1 missed it:** its two-server browser tests used plain-http addresses, which are always relayed through the viewer's server (same origin). A new step in `tests/test_v271_ui.py` plays a shared title the direct, cross-origin way, fails on 2.7.1 and passes now (and checks that real segments are downloaded).

## 2.7.1 -- 2026-11-28
Fixes from testing 2.7.0 sharing on two real servers (one on each side, sharing both ways). **No schema change (stays 16), no new client needed.** Nothing to configure: on the first start the server repairs the sharing rows that 2.7.0 left stuck.

**Watching a shared title**
- **Play works on a shared movie.** The details page of a shared title gave the player no list of qualities, so the web player threw an error on Play and did nothing. It now gets the full playback object (qualities 1080p / 720p / 480p; the sharing server still applies the quality and transcode limits it granted).
- **Cast, directors, writers and "similar movies" show on shared titles.** The sharing server sends names (no photos or person pages) and the list of similar titles; they are kept for a few hours. A 2.7.0 sharer simply sends nothing. Shared titles never link to person pages.
- **A proxied shared stream played its playlist and then nothing.** When this server relays a stream (a plain-http peer address), the segment addresses were rewritten wrongly and the query string was dropped, so every segment was a 404. Fixed (found by the new browser test).
- **The "..." menu on a shared title** no longer offers Fix match, Home rows, + Tag, Artwork settings, Download file or File info; the server also refuses pin, tag and match calls for shared (negative) ids.

**Stopping, leaving and removing: one direction at a time**
- **One peer row serves both directions**, and 2.7.0 treated "leave" as cutting both. Now stopping what I share leaves what is shared *with* me alone (and the other way round); a server stays active while either side still shares.
- **When the other server stops sharing, its libraries leave at once.** Before, they stayed (greyed, unplayable) until you pressed Remove. Now they are removed as soon as the notice arrives (or the next health check or sync notices), and the Sharing tab shows a dismissible "X stopped sharing with you" notice. A partial change (it took one library off) removes just that library.
- **Remove sends one leave notice**, when the last library of that server goes (it used to send one per library; the second got a 403 and logged an ERROR traceback). A 403 "not active" on a leave is treated as done. Removing one of several libraries keeps it removed (a later sync does not bring it back); a new share code brings it back.
- **Upgrade repair (runs at every start, safe to repeat):** a server that still shares libraries to this one but was marked revoked is made active again; libraries still listed from a server that told us it stopped sharing are removed (its notice stays until dismissed).

**Edit a share**
- **Edit button on each server in "Libraries I share"**: change which libraries, the best quality, streams for the server, streams per person and transcoding. Libraries you keep keep their other settings (2.7.0's `set_grants` reset streams-per-person to 1); libraries you take off end their running streams at once and tell the other server; ticking none stops sharing. Unknown libraries, qualities and shared-with-me ids are refused. Recorded in Activity ("Changed what is shared").

**The dot beside a shared server**
- **Green when it answers, red only when it cannot be reached, grey when sharing was stopped.** 2.7.0 never turned green (the state `ok` was not mapped) and went red when the other side removed its copy. A cheap signed check (`GET /api/fed/libraries`) runs in the background for each server that shares with this one: at most once a minute (30 s after a failure), started by the library list and the Sharing tab; it also notices a library added or removed and syncs. The dots refresh every 30 s in the open app.

**Smaller**
- **Invite someone and the share-limits picker list only this server's own libraries**, never libraries shared with it; the server drops shared (negative) ids from invites and share codes.
- **Account tab:** Signed-in devices and My recent activity moved to the bottom of the page; each shows the 3 most recent and scrolls the rest.
- **"synced 0.26799s ago"** on the Sharing page is rounded to whole seconds.
- **Tests:** `tests/test_v271.py` (two servers sharing both ways, 70+ checks), `tests/test_v271_ui.py` (headless Chromium: click Play on a shared movie and see video data, cast and similar, the menu, Invite, Edit, the Account page); stale version pins in `test_v270.py` and `test_v2610.py` now say "or later", and `test_v270.py` expects libraries to leave at once.

## 2.7.0 -- 2026-11-28
Two things people asked for: **invite another hoster's server with a code** (no account on yours), and **reset a forgotten password** from the screen. One schema change (15 to 16, a `media-server.db.pre-schema16` snapshot is written first). Android app 2.5.0 adds the Forgot password and "choose a new password" screens; older apps keep working (the server answers a temporary-password sign-in with a clear 403 `must_change_pw`).

**Invite a server (Settings > Users > Invite, or Sharing > Invite a server by email)**
- **One email, two ways in.** An invite now has a kind: *login + server code* (default), *server code only*, or *login only* (the old behaviour). The email carries a 12-character code, an **Add to my server** button and this server's fingerprint, and (for the first kind) the usual account link. Using one path retires the other. Codes last 7 days (24 h to 30 days), work once, and are stored only as a keyed hash.
- **The link opens a page on the sharer's server** (`/#/share/CODE`) that asks for the visitor's own server address and sends them there (`/#/add-share`). They sign in, see the libraries and the fingerprint (checked against the one in the invite) and press **Add to my server**. A redeemed code connects straight away and shows in Activity (kind "Shared servers").
- **Safer pairing.** The reply to a redeem is signed by the sharer's key and checked against the server id; a server that answers with a different identity is refused, and later syncs notice an identity change. Wrong codes are limited per address and globally (then a 15-minute pause); the first redeem wins a race.
- **Defaults for what is shared:** direct playback from the sharer's server, up to 1080p, 2 streams per server, 1 per person, no downloads. Quality and rate caps are enforced (`max_mbps` and "no transcode" used to be ignored). The sharer sees the visitor's name unless the other admin turns names off (opaque id otherwise).
- **Stopping is immediate.** Revoking ends the other server's running streams, makes their tickets fail at once and tells them (they grey the library out with a Dismiss button). A leave or an identity change is shown on the Sharing page.

**Sharing bugs fixed along the way**
- **Catalog sync never stored items.** The `remote_items` insert had one `?` too many, so every sync failed after the libraries were listed and a shared library showed no titles. Fixed.
- **A third play was refused for six hours.** Playback tickets and per-peer stream counts lived in memory with no end marker; they are now stateless HMAC tickets plus a `peer_streams` table, per-person limits are "newest wins", and restarting the server no longer kills a playing stream.
- **Local-priority was a no-op.** A shared stream now never evicts a local one, and new shared streams wait when the server's transcode slots are nearly full.
- **Remote plays were missing from Activity.** They are recorded ("<Name> via <Server>").
- **Invite and share links ignored Settings > Email > Public address.** `server.py` defined `_base_url()` twice; the later one (Host-header based) won. The duplicate is gone.
- **One bad Activity row could stop the activity log from writing.** A dict passed as `actor` made the batch insert fail forever; the writer now coerces it and the callers are fixed.

**Reset a forgotten password**
- **Forgot password?** on the sign-in screen (web, phone app, TV): username or email, one message with a link and an **8-letter code** for a TV, valid 1 hour, single use. The answer is the same whether or not the account exists. Mail goes out through the server-wide SMTP account and only when Settings > Email > Public address is set (a link is never built from an anonymous Host header). Without email set up the screen says to ask the admin.
- **Admin: Reset password** (Settings > Users): a one-time **temporary password** (shown once, 14 characters, the person must choose their own at once), or a **reset link and code** (24 h, copy / QR / email). A reset signs the person out everywhere.
- **Choosing a password:** *Sign out my other devices* (on by default) in My account and in the forced-change dialog; the device you are on stays signed in. `must_change_pw` is now enforced on the server: every endpoint except `GET /api/me`, `POST /api/me/password`, the device list and sign-out answers 403 `{"code":"must_change_pw"}` until a new password is set.
- **Email on your own account** (My account > Email, needs your current password) so Forgot password works for you.
- Limits: 5 requests per address per 15 min, 3 per account per hour, 10 wrong codes per address per 15 min (plus a global 200 per hour). Tokens and codes are stored only as hashes and never appear in Activity or logs.

**Not in 2.7.0 (design 2.7.1)**: an approval mode for codes, blocking one visitor, a per-server activity page, downloads from shared servers, key rotation.

**Tests:** `tests/test_v270.py` (two servers, a fake SMTP; 133 checks incl. the 15 to 16 migration from a real 2.6.10 database) and `tests/test_v270_ui.py` (23 checks in headless Chromium, skipped when Playwright is missing).

## 2.6.10 -- 2026-11-27
A fix on top of 2.6.9 so an offline download can start while a paused or abandoned transcode is still sitting on the server. Schema stays at 15. A 2.4.10 phone app (and this server’s Downloads page) show “Waiting until playback finishes” when a prepare is waiting on playback. Older apps keep seeing `state: preparing` and do not need an update — they must not receive a different `state`, or they mark the grant as failed.

- **An ahead-paused or abandoned transcode no longer blocks offline prepares.** `preload.busy()` (and therefore the offline job loop) used to treat any live ffmpeg process as busy, including one SIGSTOP'd because it was already far enough ahead of the player, or left running after the client went away. A session now counts as busy only when `last_access` is within 30 seconds (override with `MS_SESSION_BUSY_S`, 1–600). Direct Play still uses its existing 20-second window. When someone actually starts watching, `yield_to_playback` / `offline.yield_now()` still pause a running download job and resume it after 10 seconds idle.
- **The grant and status API sets `waiting_for_playback: true` when a queued job is waiting on playback.** The JSON `state` stays `preparing` (and the stored grant state stays `preparing`) because the 2.4.4 / 2.4.9 Android app treats any other `state` as a failed grant. `job.waiting_for_playback` is also set. Once playback is idle the flags go away and the encode can start. The Downloads page in this server shows “Waiting until playback finishes”; a 2.4.10 phone app does the same.
- **Regression test:** `tests/test_v2610.py` pins the last-access busy window (including `MS_SESSION_BUSY_S`), and the grant JSON for queued, running, and ready grants.

## 2.6.9 -- 2026-11-27
A fix on top of 2.6.8 so a mid-watch resume can start, and so an HEVC remux can start at all. Schema stays at 15. No new client is needed.

- **Resuming a transcode no longer returns HTTP 500 on the first segment.** `playlist()` always listed a VOD from segment 0, even when `kickoff()` started ffmpeg later (for example segment 47 at 1:34). The 2.6.7 guard correctly refused to rewind that run for a stray `seg0` request, but `get_segment(0)` then returned `None` and `_hls_segment_response()` raised HTTP 500 "Transcode failed". ExoPlayer on Android TV reported `ERROR_CODE_IO_BAD_HTTP_STATUS` and dropped back to the details page, even though ffmpeg was writing segments from the playhead. The playlist now uses `#EXT-X-MEDIA-SEQUENCE` at the session's `start_seg` and lists only from that segment, including when a later playlist reload arrives with `start=0` and kickoff keeps the playhead. A still-ignored early segment request returns 404, not a fake transcode failure.
- **An HEVC remux no longer 500s on `Session.start()`.** Remux does not enable hardware (`profile == "remux"`), so `stages` started as `["cpu"]`, and the no-CPU-HEVC filter then left `[]`. Logging `self.stage` in `start()` raised `IndexError: list index out of range` from `hls_playlist` -> `kickoff` -> `start`. The filter is skipped for remux (it is stream copy, not a CPU HEVC encode), and an empty `stages` list falls back to `["cpu"]`. This was already present in 2.6.7 and was not introduced by 2.6.8.
- **Regression test:** `tests/test_v269.py` pins the mid-start playlist shape, the 404-vs-500 status for an ignored backward segment, and a non-empty `stages` list on an HEVC remux session.


## 2.6.8 -- 2026-11-27
A fix on top of 2.6.7 so **remux delivery works for HEVC titles**. Schema stays at 15. No new client is needed; the Roku channel re-enables remux with a one-line change (`RemuxEnabled()` in `roku/source/utils.brs`), and the native Android TV player benefits with no APK change.

- **An HEVC remux now plays instead of producing no picture at all.** `_remux_cmd()` deliberately muxes HEVC as fMP4 (`init0.mp4` + `seg0.m4s`, cut at `-hls_time SEG`) because hls.js cannot play HEVC in MPEG-TS, but the playlist served for a remux was built by `playlist()`'s bounded branch, which hardcodes `seg%d.ts`, pins `#EXT-X-VERSION:3` and ignores its own `fmp4_init` argument. So the playlist advertised `.ts` names with no `#EXT-X-MAP`, the `.ts` segment route has no codec guard and returned the `.m4s` bytes anyway, and the client was handed fMP4 fragments with no init segment. It could never decode a first frame, so every HEVC title badged "Remux ready" burned the client's start timeout and then fell back to transcoding. H.264 8-bit remux was unaffected, which is why this looked intermittent rather than broken. `hls_playlist()` now passes `bounds=None` whenever the stream needs an init segment, taking the generic branch that already emits `#EXT-X-MAP`, `.m4s` names and `#EXT-X-VERSION:7` -- the same playlist shape an HEVC *transcode* has always used successfully. The session still gets its keyframe plan: `get_session()` derives bounds itself.
- **The tail of an HEVC remux no longer 404s.** `Session.nseg` was `len(bounds)` whenever a keyframe plan existed, but an HEVC remux is cut by the hls muxer at `-hls_time SEG`, not at those bounds -- and a real plan is sparser than the muxer's segments (`probe_bounds()` keeps a split point only 3 s or more past the last one, while `SEG` is 2 s). A 30 s title has 15 segments but about 10 bounds, so segments past that count were rejected by `n >= s.nseg`. The HEVC-remux case now uses the duration-based count; H.264 remux still uses the plan.
- **Regression test:** `tests/test_remux_hevc_268.py` pins both, plus a guard that the bounded branch really cannot carry fMP4 (which is why the route must null `bounds`) and that H.264 remux still segments at the probed keyframes. The nseg test fails on 2.6.7 and passes here.

## 2.6.7 -- 2026-11-27
A fix on top of 2.6.6 so a mid-watch transcode is not torn down and restarted from the opening. Schema stays at 15. No new Android app is needed (the native Android TV player, the in-page player, and the Roku channel all benefit from the server change).

- **A stray start-at-zero request no longer rewinds a transcode that is already running later in the title.** The HLS playlist is a VOD list from segment 0, so a client such as the Android TV ExoPlayer can ask for `start=0` or segment 0 while you are an hour in. The server used to stop ffmpeg and start again at the opening, which wiped the playhead segments and made the player exit. A live or paused encode now keeps its place. If ffmpeg has already exited, it restarts at the playhead, not at the opening.
- **Leftover later segments from the previous run no longer look like a huge buffer ahead of a restart at 0.** That false “ahead” figure was pausing the new encode before the first segment was written, so hardware fallback could sit on “no output after 20s.” `highest_done()` now ignores those leftovers.

## 2.6.6 -- 2026-11-27
A small player change on top of 2.6.5: the first-load wait no longer shows a “Buffering…” line. Schema stays at 15. No new Android app is needed (the in-page player, including the phone WebView and a TV web session, is served by this package). The Roku channel and the native Android TV ExoPlayer are unchanged.

- **A centered circular progress ring in the Movinite purple accent replaces the first-load “Buffering…” message.** Mid-play rebuffers use the same ring, without that word. The ring is determinate when the player has a real readiness signal: seconds already buffered versus a 2-second start threshold, HLS fragments loaded versus the one segment needed to start, or the server’s new `/api/items/{id}/play-start` count of transcode/remux segments ready for this viewer. If none of those are known yet, the ring spins and no percentage is invented. The 12-second no-picture fallback is unchanged, and the overlay hides only once `videoWidth > 0`.

## 2.6.5 -- 2026-11-27
A fix on top of 2.6.4 so Direct Play and transcode are not starved by a looping transcode, and so the phone web player does not get stuck on Direct Play for HEVC and 4K. Schema stays at 15. No new Android app is needed (the in-page player is served by this package). The Roku channel itself is unchanged in this release.

- **Bogus client display sizes no longer cap a title at 360p.** A Roku channel bug sent `disp=88 dec=88`, and the server treated 88 pixels as a real screen, so a 4K file was transcoded to 360p and stalled. Values below 480 pixels are ignored. If the client reported only a bogus size, the cap is 1080p. A missing size is still no cap. The channel bug itself is not fixed here (`roku/` is unchanged).
- **A transcode that produces no output no longer tears down and restarts in a tight loop.** After a VAAPI stall the session still falls back to CPU and stays there. Empty starts of the same session are rate-limited (three in 60 seconds, then a 45-second backoff). The wait loop no longer extends its deadline forever when a restart is skipped. Opening a new stream, including Direct Play of the same file, pauses a runaway transcode that still has no output, so it cannot keep the share busy.
- **Destroying a session no longer raises `FileNotFoundError` on `ffmpeg.log`.** If the session directory is already gone, `start()` logs a warning and returns instead of crashing.
- **The phone web player treats `direct_maybe` for HEVC or 4K as a transcode, not Direct Play.** The 12-second no-picture watchdog now clears only once `videoWidth > 0`, not on `canplay` or `readyState` alone, so a silent first-byte event cannot cancel the fallback.

## 2.6.4 -- 2026-11-27
A quick fix on top of 2.6.3 so the Roku app (and other non-browser clients) can finish sign-in. Schema stays at 15. No new Android app is needed. The Roku channel 0.1.4 reads this new JSON field and still accepts the cookie if a later server already set it.

- **Password sign-in and phone-code approval now return the session token in the JSON body, as well as the `ms_session` cookie.** In 2.0–2.6.3 `/api/login` and an approved `/api/pair/poll` only set the httponly cookie and (for poll) removed `token` from the JSON. The web player is unaffected because it uses the cookie. Roku's `roUrlTransfer` often does not expose `Set-Cookie` in response headers, so the channel could sign in successfully and then show "Signed in, but no session cookie was returned," and a phone approval of the TV code never completed on the TV. The cookie is still set, so browsers and the Android app are unchanged.

## 2.6.3 -- 2026-11-27
A quick fix on top of 2.6.2 plus a sideloadable Roku channel. Schema stays at 15. The Android app is unchanged; the new Roku app is sideloaded and is not a store release.

- **A native Roku app (BrightScript / SceneGraph) can be sideloaded from `roku/`.** It talks to the existing Movinite API: server URL (default `https://movies.example.com`), phone-code or password sign-in, Home rows with the same poster rules as 2.5.10, Libraries, a remote Search keyboard, a details page, resume / progress, HLS playback, Direct Play of MP4 when the Roku can decode it, text subtitles as WebVTT, and PGS / VobSub burn-in. It reports real device caps (`native=1`, HEVC, audio, HDR, display size) and always sends `mkv=0`, because Roku cannot Direct Play Matroska.
- **`mkv=0` is now honored when a native player advertises caps.** In 2.4–2.6.2 a missing `mkv` flag defaulted to “Matroska is fine,” but an explicit `mkv=0` was also treated as true (`_flag(...) or True`). Roku clients can now tell the server not to offer Matroska as Direct Play.
- **Sign-in tokens work as a Bearer header or `ms_session` query, not only as a cookie.** Roku’s Video and Poster nodes do not keep a browser-style cookie jar, so the channel sends `Authorization: Bearer …` and, for HLS segments and artwork, `?ms_session=`. Playlists only embed that query when the client asks (`embed_session=1`, a `Movinite-Roku` user-agent, or a request that already had `ms_session`). The web player is unchanged and still uses the cookie alone. Device lists show “Movinite app (Roku)” for this channel.

## 2.6.2 -- 2026-11-27
A quick fix on top of 2.6.1 for Direct Play sitting on “Starting direct play — Waiting for the first picture…” until you change the quality. Schema stays at 15. No new Android app is needed.

- **Direct Play now stops background remux and subtitle work, the same way a transcode already did.** Prefetch of remux cut points kept reading the library share after you pressed Play on the original file, so the first picture could hang (The Iceman, a 1080p H.264/AAC MP4 that was already set up for streaming, was one case). The web player only fell back on an error, not on a hang, so the wait overlay stayed up until you picked a transcode quality, which starts immediately because a transcode already yields that background work. Direct Play now yields too, and counts as “busy” for 20 seconds after each read so the NAS stays free while you watch.
- **If the first picture still does not arrive within 12 seconds, the player switches to remux or transcode on its own.** That is the automatic version of changing the quality.
- **The 2.4.4 phone app no longer advertises itself as the native TV player.** `playNative` exists on phones but returns ok=false, so Play uses the in-page player. The web app was still sending `native=1`, which could offer Direct Play of HEVC Matroska files the phone WebView cannot start reliably. Television ExoPlayer is unchanged.


## 2.6.1 -- 2026-11-27
A quick fix on top of 2.6 for Heart of the Beast playback and for picture-based captions turning the video green. Schema stays at 15. No new Android app is needed.

- **Heart of the Beast is no longer treated as HDR.** The file is 10-bit BT.709 (its own tags say so) with leftover HDR mastering-display metadata copied into the file. 2.6 read that metadata and converted the picture as if it were HDR10, which made the colors green, yellow and cyan and forced a slow software conversion that could not keep up (the player sat on “Transcoding 1080p · HDR10 with GPU tone-mapping · buffering…”). 2.6.1 trusts an explicit BT.709 label and leaves the file alone, so the picture looks natural and the GPU just scales it (about 9–10× real time). Titles that were already stored as mistagged HDR are re-checked on the next play and by the idle backfill.
- **Dolby Vision 8.1 (One Last Shot and similar) still gets a real HDR-to-SDR conversion, now fast enough to play smoothly.** The conversion runs at 1080p with libplacebo (or zscale + hable if that filter is missing) after a CPU decode, then encodes on the GPU, at about 1.6× real time. Well-tagged HDR10 like Joker is unchanged and still uses the GPU tone-map (about 7× real time).
- **Turning on picture-based captions (PGS / VobSub) no longer turns the video solid green on Intel GPU servers.** In 2.3–2.6 the burn-in decoded on one VAAPI device and uploaded the subtitle plane to a second one, then mixed them with `overlay_vaapi`. On the Arc A310 that produced a solid green picture (seen on 4K titles from the phone). 2.6.1 uses one shared device: decode, scale and (when on) HDR tone-map on the GPU, download to normal video, overlay the subtitle on the CPU, then upload for the GPU encoder. `overlay_vaapi` is no longer used. 4K to 1080p with subtitles stays above real time. Text subtitles (SRT / ASS / WebVTT) are unchanged: they are still served as sidecars and never restart the transcode. The TV app uses the same burn-in path, so it gets the same fix.

## 2.6 -- 2026-11-27
An HDR detection update on top of 2.5.10. After 2.5.10 the version rolls to the next minor (the third digit maxes out at .10). Schema stays at 15: additive `hdr_type` and `hdr_primaries` columns are added on items, with no schema bump. No new Android app is needed.

- **Tone-mapping now also applies to Dolby Vision 8.1 and mistagged HDR10 files.** 2.2 already converted properly tagged HDR10 and HLG (transfer `smpte2084` or `arib-std-b67`) when **Settings → Transcoding → HDR to SDR** is on. Files that only carry a Dolby Vision configuration record (profile 8.1, whose base layer is PQ even when flagged as bt709) or HDR10 mastering-display / content-light metadata with BT.2020 or P3 primaries on a 10-bit stream were treated as ordinary video and looked washed out. Those are now detected and converted too.
- **Genuine 10-bit SDR is left alone.** Detection uses the transfer function, the DOVI record, and mastering / content-light side data — not “10-bit 4K” by itself.
- **The detected type is stored** (`hdr10`, `hlg`, `dv5`, `dv7`, `dv8`, `hdr10-mistagged`, or `sdr`) along with the mastering primaries when they are known (`hdr_primaries`, for example `smpte432` for Display P3), so playback does not have to probe the file again. Unclassified 4K Main 10 titles are filled in by a light idle job. Both columns are additive; schema stays at 15.
- **Conversion uses VAAPI `tonemap_vaapi` when it is available**, with a software zscale + hable fallback. Mistagged files have their input transfer set to smpte2084, and their primaries set to the file’s mastering display (Display P3 / `smpte432` for Heart of the Beast, not BT.2020). Dolby Vision 8.1 is mapped in software (then uploaded for a GPU encode) because Intel’s `tonemap_vaapi` needs mastering-display metadata that those files often lack. Dolby Vision profile 5 has no HDR10 base layer: it is skipped (with a log line) unless ffmpeg’s libplacebo filter is present.

## 2.5.10 -- 2026-11-27
A poster-art fix on top of 2.5.9, for the phone, the television, and the desktop. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so these are server/web changes only.

- **Everywhere an episode, show, or season is shown, the 2:3 poster is used when one is available.** 2.5.8 already did this for Continue Watching, My List, Recently added, search results, and other home-style rows. This version extends that to the episode details page and the episode list on a show details page, and uses the same fallbacks everywhere else an episode image appears (including Up Next and the now-playing card): the series poster first, then the season poster, then the episode still as a last resort. If only a still is available, the still stays in a 16:9 box so it is not cropped into a tall frame.
- **Episode details show the show's poster, not the wide still.** The poster is a centered 2:3 image (about 55–60% of the phone width; on a television it keeps the existing first-screen cast layout). The page backdrop uses the series backdrop when one exists. Movie details poster size is unchanged.
- **The show details episode list uses the same poster, with SxxExx and the episode name laid out as a clean list** (portrait thumb, episode code, title, duration, and the play button). The list API now includes the series and season art so the client can pick the right image.
- **Fixed: on the Android TV, some 4K movies with many subtitle tracks stayed on "Transcode 1080p".** Subtitles now load in the background in one pass, and playback starts right away. No new Android app needed.

## 2.5.9 -- 2026-11-27
A television search and slide-out fix on top of 2.5.8. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so these are server/web changes only. Phone and desktop search are unchanged.

- **TV Search works with a dark page and an on-screen keyboard.** Opening Search used to show a solid blue screen with a faint, unfocused input and no way to type except Back. Search now stays on the dark #0F1115 theme with the slim rail still visible, autofocuses a D-pad keyboard (A–Z, 0–9, space, backspace, clear) with a white focus, and updates live results as poster rows (movies, shows, episodes using the series poster, and music). Up from the results returns to the keyboard; Left from the first key or the first result goes to the rail; Back goes home.
- **You can move past Search in the slide-out menu.** Pausing on a menu row no longer auto-opens it, which had jumped focus back to Home as soon as you pressed Down from Search and made Libraries and Settings unreachable. Up and Down now walk every item (Profile, Home, Search, My List, each library, Settings) while the menu stays open. Right or Back closes it and returns focus to where you were. Opening with Left focuses the matching item (Home opens on Home, Search on Search, and so on) without a brief focus loss.
- **The slide-out and the slim rail show the same items, and the open menu is wider.** The rail is Profile at the top, with Home, Search, My List, Libraries, and Settings centered below, matching the slide-out order. Because the menu is tucked away when closed, it now uses about 28% of the screen (~538px at 1080) with larger type and taller rows so library names like "Northshore Feature Films" are no longer cut off. The page behind it stays dimmed.


## 2.5.8 -- 2026-11-27
A card-art fix on top of 2.5.7, for the phone, the television, and the desktop. Schema stays at 15 (new optional columns on the shared-title cache only). No new Android app is needed.

- **TV episode cards in home-style rows use the show's poster, not the episode still.** Continue Watching, My List, Recently watched, Recently added, search results, and other rows showed a wide 16:9 still ("the clip") for an episode, next to tall movie posters. Those cards now use the parent series' 2:3 poster, in the same size as a movie. The card title is the series name; the subtitle is SxxExx, plus the episode name when it fits. The progress bar and the watched check are unchanged. If the series has no poster, the season poster is used, then the episode still (still in a tall card). Shared (remote) episodes use the same art once both servers are on this version. Episode lists on a show details page still use the stills.
- **On a television, focusing an episode in a row uses the series backdrop in the hero,** with the series title (and the episode code in the facts line). The show details page is unchanged.


## 2.5.7 -- 2026-11-26
A typography and layout fix on top of 2.5.6, for the television and for phones. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so these are server/web changes only. Desktop is unchanged.

- **The first TV home poster is no longer cut off by the left rail, and the rail is slimmer.** In every home row, the first poster's left edge (and its white focus border) used to sit under the solid rail. Rows now start after the rail with a safe gap, and focusing a poster scrolls the strip so the scaled card and its border stay fully visible. The collapsed rail is narrower (about 3.5–4% of the screen) with slimmer icons. The profile icon stays pinned at the top and can be focused with the remote; the Search, Home and Libraries icons are vertically centered in the remaining space. The slide-out menu is a little narrower too.
- **TV focus uses a single white style, not a double border.** Action buttons (Resume, Play from start, Mark watched, Download), slide-out items, and rail icons no longer draw a thick white outline plus a purple or white outer ring. Focused buttons fill white with dark text; posters and rail icons use one solid white border. The leftover "N of the top-billed" count above Cast on a movie details page is hidden on TV.
- **The see-through phone top bar is on every screen, not just movie pages.** Home, Libraries, Search, Downloads, Settings, and lists use the same transparent header as the details pages from 2.5.4 (a soft top fade and icon shadows over the #0F1115 page, never a gray or frosted bar). Content scrolls under the bar. The bottom tab bar is unchanged. The Android app's system status bar is still the app's dark color — matching that area would need a new app build, and is not part of this update.


## 2.5.6 -- 2026-11-26
A typography and first-load fix for the television, on top of 2.5.5. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so this is a server/web change only. Phone and desktop are unchanged.

- **The TV home no longer shows a white vertical line or a solid blue flash on first load.** Before the first backdrop arrived, the page sat on a bright solid color and the slim left rail had a visible 1px seam down the screen. The page, the rail, and the hero now use an opaque #0F1115 fill (the same dark color as the rest of the app) until the artwork loads, and the rail no longer draws a right-edge border.
- **White title text stays readable on a bright backdrop.** The left-to-right fade behind the hero text (and on the movie and show details pages) is stronger on the left, and stays relatively clear on the right.
- **Cast photos fit on the first screen of a movie details page.** The empty gap under the poster and synopsis is gone, the poster is about 35–40% of the screen tall, the synopsis is limited to four lines, and the cast row (photos about 16–18% of the screen tall, with names) sits fully on screen at 1920×1080 and on a short 960×540 TV WebView, with no scrolling required. Focus rings stay visible and unclipped. On a show page, season tabs and episodes can still scroll below.

## 2.5.5 -- 2026-11-26
A typography and spacing fix for the television, on top of 2.5.4. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so this is a server/web change only. Phone and desktop are unchanged.

- **The TV home title and posters are larger, and the top tabs are hidden.** The For You / Recently Added / Libraries tabs are turned off for now (the code stays behind a flag so they can come back). With that bar gone, the movie title starts farther down the screen (about 8%) and is about 11% of the 1080-tall layout (~119px), a little larger than the first 2.5.5 pass, and long titles can wrap to two lines without being cut off mid-letter. Short TV WebViews (960×540 CSS at DPR 2) use that same 1080 layout, scaled to the window, so the title and posters look the same size as on a 1080 preview. The year, duration, genre, rating and description scale up with it. Posters are about 24% of the screen tall, and the next row still peeks at the bottom (~15%). The focused poster keeps a full white border: the row leaves room for the 13% scale, so the top is no longer clipped and the poster no longer overlaps its row label. The left rail icons are larger and sit in from the edge (about 4% TV safe area). The hero backdrop starts updating as soon as a poster is focused, and neighboring backdrops are preloaded. The hero text still sits above the focused row.
- **The TV details page fills the screen the same way the home does.** Opening a movie, a show, an episode, or a shared title uses the 1080 layout (scaled on a short WebView). The backdrop is full-bleed and sharp, with a left-to-right fade and a fade into the rows below. The title, year, synopsis, buttons, cast and episode list are large and readable, with a visible white focus border that is not clipped. The first screen is filled; the lower sections scroll normally. The phone details bar from 2.5.4 is unchanged, and scrolling on the phone still keeps that bar see-through.

## 2.5.4 -- 2026-11-26
A visual fix on top of 2.5.3, for phones and the television. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so both changes are server/web only.

- **The phone details top bar stays see-through while you scroll.** On a movie, episode, or show details page, the header (logo, search, server status, avatar) stays transparent over the backdrop at every scroll position. It no longer switches to frosted gray or tinted glass after you scroll. A slightly stronger dark fade and icon shadows keep the controls readable over the page underneath. Other phone pages (home, libraries, and the rest) still use the solid charcoal bar. Desktop is unchanged. The bottom tab bar is unchanged. The Android app's system status bar is still the app's dark color.
- **The TV home matches a Plex-style fixed hero and a single row slot.** The selected movie stays in the top ~62% of the screen (title, year, duration, genre, rating and a short description on the left; a vibrant backdrop on the right, with a heavy left-to-right fade into the dark background and a fade down into the rows — no uniform dark overlay). The page itself does not scroll. The focused poster row always sits in the bottom ~38%; moving down slides the previous row away completely and leaves the top of the next row peeking at the bottom. The row title sits above the posters. The focused poster scales up about 13% with a solid white border and no glow; titles and captions under the cards (including “Because you watched…” and “Picked by an admin”) are hidden. Unfocused posters stay at normal brightness. The For You / Recently Added / Libraries tabs show on load, slide up and hide when you move down from the first row, and come back when you press Up from that row. Hero text and the backdrop update immediately when you move left or right (a short debounce still covers rapid key-repeat). This also fixes the 2.5.3 bug where a 560px reserved top on a shorter TV WebView (for example 960×540 CSS pixels at 2× density) left a black lower half with no posters. The layout fills the window with a fixed pane and moves a rows track by a pixel pitch (no 100vh, clip-path, or mask). The rail and the 2.1.4 Left / rail / slide-out behavior are unchanged; the screen dims more heavily while the slide-out is open. Details and player pages still scroll normally. Phone browsing (aside from the details bar above) and desktop are unchanged.

## 2.5.3 -- 2026-11-26
A TV-home layout fix on top of 2.5.2. Schema stays at 15. No new Android app is needed — browsing on the television uses the WebView, so this is a server/web change only.

- **The top of the TV home stays reserved for the selected movie.** On the Plex-style TV home (For You, Recently Added, and Libraries), the backdrop, title, details, description and cast stay in a fixed area at the top. Only the poster rows below that line scroll. Moving down to a lower row (for example Recommended for you) snaps that row up just under the hero; earlier rows scroll away above the line and are clipped, instead of sliding over the title and colliding with the tabs. Hero updates on focus are still debounced as in 2.1.4. The rail, the tabs, and the Left / rail / slide-out behavior are unchanged. Phone and desktop are unchanged.

## 2.5.2 -- 2026-11-26
A visual fix on top of 2.5.1, for phones only. Schema stays at 15. No new Android app is needed.

- **The phone top bar matches the movie backdrop.** On a movie, episode, or show details page, the header (logo, search, server status, avatar) is transparent so the page's blurred backdrop continues up behind it, with a soft dark fade so the icons stay readable. As you scroll, the bar becomes frosted glass tinted to the artwork's color (taken from the backdrop in the browser; a dark glass is used if that isn't available). Other phone pages keep the current solid bar. Desktop and TV are unchanged. The bottom tab bar is unchanged. The Android app's system status bar is still the app's dark color — matching that area would need a new app build, and is not part of this update.

## 2.5.1 -- 2026-11-26
A visual fix on top of 2.5: the profile menu and the server status dropdown (and the other page dropdowns that already shared that chrome) use a glossy charcoal-to-graphite style instead of the 2.4.2 purple glass. Schema stays at 15. No new Android app is needed.

- **Glossy gray dropdowns.** The shared popover fill is a charcoal-to-graphite gradient (about #2b2e35 at the top to #16181d) with a faint white sheen across the top third, a 1px light highlight on the top edge, a frosted blur, a fine light border, and a soft shadow. Text stays readable. Hovered rows go light gray, not purple. The avatar and the status dots keep their purple accents. Opening one menu still closes the others. The TV slide-out is unchanged. The CPU and RAM tiles inside the server status panel use the same glossy gray; the rings, dots and usage bars keep their purple accents.

## 2.5 -- 2026-11-26
Watch progress for titles played from a shared (remote) server, on top of 2.4.4. Schema 15. No new Android app is needed — the phone, the TV app and the web UI all use the same progress API.

- **Shared titles show up in Continue watching.** Playing a film or episode from another Movinite server used to leave no trace: progress was posted with the shared item's negative API id, which could not be stored in the local `progress` table (that table only accepts ids from this server's `items` list, and foreign keys are on). The player swallowed the error, so resume was always 0 and the title never appeared in Continue watching or My List, on the web, the phone or the TV. Progress is now kept in a `remote_progress` table, and those titles appear in Continue watching and My List with their poster and resume position. Resume opens at the saved spot. Opening the details page for a shared title no longer fails (it expected local-only fields such as audio streams and the cast list).
- **The row stays one card per title.** If you also have a local copy of the same film (matched by TMDB id, or by title and year), the shared and local progress are merged and the local copy is preferred. The Movies / TV-only filter is unchanged. Titles you have finished, marked watched, or watched past about 95%, drop off the same way as local ones; a start under 30 seconds is ignored, as before.
- **If the other server is offline, the card stays, marked Offline.** Home and My List never fail just because a peer is down (they only read the local catalog). Opening Play shows a short message instead of an error, and the title will play again when that server is back. Libraries that have been unshared are hidden.

The first start of 2.5 copies the database to `data/media-server.db.pre-schema15` (mode 600) before applying schema 15.


## 2.4.4 -- 2026-11-26
A phone-app-only update on top of 2.4.3 (schema stays 14; no server change and no database upgrade).

- **On phones, Play uses the in-page web player again**, the same tap-to-show controls as before 2.4. After 2.4.3 fixed the "Source error," tapping the picture in the native player did nothing: that player was built for a TV remote (the on-screen chrome was toggled only by D-pad keys, and there was no touch handler). The 2.4.4 app (versionCode 12) keeps the native Media3 player on Android TV / leanback devices, and on phones and other non-television devices `playNative` returns `ok=false` so the existing in-page player takes over. Installed server 2.4.3 already honors that, so no server install is needed.
- **If the native player is opened anyway, taps work too.** A single tap on empty video shows or hides the controls (they still auto-hide after about four seconds while playing), the buttons and seek bar stay tappable, a double-tap on the left or right third seeks ±10 seconds, pinch or the Fill/Fit button toggles crop, and Close exits. TV D-pad behavior is unchanged.

## 2.4.3 -- 2026-11-26
A playback fix on top of 2.4.2 (schema stays 14; no database upgrade). The native Android player also gets a small update (versionCode 11).

- **Native playback works again.** After installing the 2.4 APK, Play handed off to the native player, which asked for a 2K HEVC transcode. The server started ffmpeg successfully, then crashed on every fMP4 (`.m4s`) segment request with `TypeError: hls_segment() takes from 3 to 11 positional arguments but 12 were given`. ExoPlayer showed "Can't play this title: Source error" and sat at 0:00. The `.m4s` route was passing `acopy` into the `.ts` handler, which did not accept that argument (and the `.ts` handler itself referenced `acopy` without declaring it). Both routes now share one helper that takes `acopy`, so HEVC fMP4 and H.264 MPEG-TS segments are served normally.
- **The native player no longer dead-ends on a source error.** If HEVC fails it retries the same height as H.264, and if that fails it opens the in-page web player. A small debug line shows the real error (for example `ERROR_CODE_IO_BAD_HTTP_STATUS · HTTP 500`) instead of only "Source error".

The 2.4.2 purple dropdown chrome is unchanged.
## 2.4.2 -- 2026-11-26
A small visual fix on top of 2.4.1 (schema stays 14; no database upgrade). No new Android app is needed.

- **Dropdowns share one purple, classier style.** The profile menu was a dark gray glass panel while the server status popup used a purple glass fill, so they looked like two different products (and could both be open at once, overlapping). They now use the same tokens (`--pop-bg` and friends): a deep aubergine-to-violet gradient, a frosted blur, a fine light-purple border with a soft inner highlight, and a soft shadow. Hovered rows get a gentle purple tint, and dividers match. Sign out stays a readable red. The same chrome is used for the details "More" menu, the library More menu, the in-page player options menu, and the music volume popover. The TV slide-out is a different component and is unchanged.
- **Opening one dropdown closes the other.** Tapping the avatar closes server status, and opening server status closes the profile menu (and the other page menus listed above).

The 2.4.1 stats overlay fix (short GPU name, more see-through player stats) is unchanged.

## 2.4.1 -- 2026-11-26
A small layout fix on top of 2.4 (schema stays 14; no database upgrade). No new Android app is needed.

- **The player stats overlay keeps each value in its own column.** On a phone (and any other narrow width) the Encoder line used to print the full PCI name of the video card — for example `Idle · GPU (VAAPI) (Intel Corporation DG2 [Arc A310])` — and run over the Dropped count. The visible name is now a short label such as `Arc A310`, on a second line, with the full name in a tooltip. The 2×2 grid can shrink (`minmax(0, 1fr)` and `min-width: 0`), and cell text wraps or ellipsizes instead of painting over the next column. This is the in-page (WebView) player used by the phone app, desktop browsers, and a 2.0.2 TV app. The native 2.4 player has no stats overlay, so no new APK is included.
- **The same overlay is more see-through.** The fill is about 26% opaque (it was 38%), with a light blur and a text shadow so CPU, RAM, Encoder and Dropped stay readable on a bright scene, and more of the picture shows through.

The 2.4 native player, 2.3 Skip Intro / image-subtitle burn-in, 2.2 playback behaviour, and 2.1.4 TV remote navigation are unchanged.

## 2.4 -- 2026-11-26
Builds on 2.3 (schema stays 14; no database upgrade). A new Android TV app is included.

- **Online playback on the Android TV app uses a native player (Media3 / ExoPlayer), not the WebView.** Browse, search and the 2.1.4 remote navigation stay in the WebView. Pressing Play (or Resume) hands the title to a full-screen native player through the app bridge. The login session is the WebView cookie, applied to media requests on the native side — it is not passed through JavaScript.
- **The app reports real decoder, display and audio capabilities** (HEVC Main10, AV1, HDR10 / HLG / Dolby Vision display modes, 4K, and AC3 / EAC3 / DTS / TrueHD through AudioCapabilities). The server prefers Direct Play of HEVC, HDR and surround when those caps are present, then remux, then transcode. Remux can bitstream-copy AC3 / EAC3 when the player can passthrough. DTS and TrueHD are Direct Played in the original file when the TV or AVR reports them. The 2.0.2 app and ordinary browsers keep the previous, safer rules (no `native=1`), so a 2.0.2 APK still works against this server.
- **The native player matches the 2.2 / 2.3 playback features:** resume and progress reporting, seek-bar thumbnails, an Up Next countdown with Play now and Cancel, Skip Intro and Skip Credits buttons that take focus on the remote, a subtitle menu (text tracks are soft WebVTT; image subtitles still use a transcode burn-in), and an audio and quality menu. The on-screen controls are built for a D-pad.

Desktop and phone browsers are unchanged (they still use the in-page player). TV home-screen navigation from 2.1.4 is unchanged. 2.3 Skip Intro / image-subtitle burn-in and 2.2 playback behaviour are unchanged on the web player.


## 2.3 -- 2026-11-26
Builds on 2.2. Schema 14 (a `media-server.db.pre-schema14` backup, mode 600, is written once before the bump).

- **Skip Intro and Skip Credits.** When a season's episodes share an opening, or a file has intro/credits chapters, a Skip Intro button appears (focusable on a television; OK skips). A Skip Credits button appears when the ending starts and opens the 2.2 Up Next card (or jumps to the end if there is no next episode). Detection runs in the background, yields when someone is watching, and uses chapters first, then audio fingerprints across a season (fpcalc if it is installed, otherwise ffmpeg), then black/silence at the end of the file for credits. Settings > Account has Auto-skip intros and Auto-skip credits, saved per user and off by default.
- **Image subtitles (PGS / VobSub) are burned in when you pick them.** They are listed in the subtitle menu. Choosing one starts a transcode and overlays the pictures on the GPU when `overlay_vaapi` is available (the subtitle plane is rendered on the CPU and uploaded); otherwise the subtitle is overlaid on the CPU and the frame is uploaded for GPU encode. Text subtitles stay soft (WebVTT). Remux and direct play still cannot show image subtitles.

The installed 2.0.2 Android TV app works as-is; this is a server update. Desktop and phone layouts are otherwise unchanged. TV remote navigation from 2.1.4 is unchanged. 2.2 playback behaviour (immediate start when remux is not ready, 5.1 audio, seek-bar thumbnails, Up Next, the 4K TV cap, and HDR tone mapping off by default) is unchanged.


## 2.2 -- 2026-11-26
Builds on 2.1.4. Schema 13 (a `media-server.db.pre-schema13` backup, mode 600, is written once before the bump).

- **Play starts on the first try when remux is not ready.** Remux (copy the original video into HLS) is only offered when a keyframe plan is already cached. If the plan is missing, the player starts a transcode immediately instead of trying remux, getting an error, and falling back. An idle, low-priority job fills missing plans (and yields the moment someone presses play).
- **Surround sound is kept.** When the client can play AAC, remux copies 5.1 (or 7.1) AAC and transcodes other surround formats (EAC3, AC3, DTS) to AAC 5.1. Transcodes also keep 5.1 AAC. Stereo is used only when the client cannot play surround, or when the source is already stereo.
- **HDR to SDR tone mapping is available on the GPU, off by default.** Settings > Transcoding has a toggle. When it is on, HDR10 and HLG titles that have to be transcoded use `tonemap_vaapi`. 10-bit SDR (bt709) is never tone-mapped. It is off until it has been checked on a real HDR film (a library sample during planning was 10-bit SDR). Colour tags (`color_transfer`, `color_primaries`, `color_space`) are backfilled in the background.
- **Seek-bar thumbnails.** While the server is idle it builds a sprite strip (about one picture every 10 seconds) on the GPU. Hovering or dragging the seek bar shows the picture. Cache size is in Settings > Transcoding (default 3 GB; 0 turns it off). Work stops when someone starts playback.
- **Up Next.** At the end of an episode (or any title with a next item) a card counts down from about 15 seconds with Play now and Cancel. Cancel leaves you on the current title.
- **4K televisions are not capped at 1080p** just because the web view reports 1920×1080. Auto on a TV treats that as a 4K display so 4K remux and transcode stay available. Settings > Account has Auto / This is a 4K display / This is 1080p or smaller.
- **An honest start overlay** names the mode (direct play, remux, or transcode) and shows when it is waiting for the first picture. hls.js prefetches the first segment.

The installed 2.0.2 Android TV app works as-is; this is a server update. Desktop and phone layouts are otherwise unchanged. TV remote navigation from 2.1.4 is unchanged (first Left focuses the slim rail, second Left opens the slide-out, the top tabs are selectable).


## 2.1.4 -- 2026-11-26
Builds on 2.1.3 (schema stays 12; no database upgrade).

- **The first Left from a row goes to the slim left rail, not the slide-out menu.** In 2.1.3, Left from the first poster, a tab, or the rail opened the slide-out immediately, so the rail icons never kept focus and the menu appeared whenever you tried to use the left side. 2.1.4 moves Left within a row to the previous poster; Left on the first poster focuses the current section's rail icon (with a clear focus ring) and leaves the menu closed; a second Left on the rail opens the slide-out. Right or Back from the slide-out closes it and returns to the rail (or the last poster). Right from the rail returns to that poster. Up and Down walk the rail icons; OK activates them. Sign out still needs OK.
- **The top tabs (For You, Recently Added, Libraries) are selectable.** Up from the first row reaches the tabs with a visible focus pill. Left and Right move between tabs; after a short pause (~250 ms) that section opens, but the tab keeps focus. Down returns to the posters. Left from For You goes to the rail, not the menu. The Libraries tab scrolls to the library rows instead of opening the slide-out. If focus is ever lost, it is restored to a poster, a tab, or the rail so the outline does not disappear.
- **The home screen responds faster to the remote.** Hero backdrop changes wait about 300 ms and crossfade instead of jumping on every poster. Neighbour artwork is preloaded. On a television, page and row scrolling is instant (no stacked smooth-scroll), and the home remote only considers on-screen posters plus the tabs and rail, so each key does less work. The slide-out opens immediately even if the library list is still loading.

The installed 2.0.2 Android TV app works as-is; this is a server update. Desktop and phone layouts are unchanged. Opening a title still focuses Resume or Play at the top of the page (2.1.2).



## 2.1.3 -- 2026-11-26
Builds on 2.1.2 (schema stays 12; no database upgrade).

- **The TV no longer hits "Too many checks; wait a moment" while waiting for a phone approval.** In 2.1.2 the television asked the server every 1.5 seconds whether the code had been approved, but the server only allowed 90 checks per address in 10 minutes — not enough for a 10-minute code (about two minutes of waiting tripped the limit). On a 429 the TV also showed that error and kept checking just as often. 2.1.3 checks about every 3 seconds, slows down further if the server asks it to wait, and does not show that error on the sign-in screen.
- **The check limit is now per code and real client address**, and is large enough for a full 10-minute code (400 checks per code+address in 10 minutes, with a separate coarser cap per address). The real client address behind a trusted proxy is still used (CF-Connecting-IP, then X-Real-IP, then X-Forwarded-For).
- **Sign in with a username and password stays available.** Opening the password form stops the approval checks, so a "too many checks" message can no longer appear on (or block) the password screen. Password sign-in is not part of the check limit.

The installed 2.0.2 Android TV app works as-is; this is a server update.


## 2.1.2 -- 2026-11-26
Builds on 2.1.1 (schema stays 12; no database upgrade).

- **The web top bar is hidden on a television.** Search, poster sounds, server status and the account button in the web header stay on desktop and phone only. On a TV, the Plex-style tabs (For You, Recently Added, Libraries) and the clock remain. Search, Sign out (on the profile row) and Settings are in the slide-out menu on the left. The desktop and phone header still uses the same dark color as the sidebar (2.1.1).
- **The TV tab bar is transparent** over the backdrop, with a soft fade and text shadow so the tabs and clock stay readable.
- **Moving the remote around the tabs or the slide-out menu changes the view without pressing OK.** After a short pause (~250 ms) on a tab or a menu item, that section or page opens. Sign out (and other destructive or confirm-only actions) still need OK. Back is unchanged.
- **Remote: Up from the tabs stays put; Left opens the menu.** From the first poster row, Up still reaches the tabs; Down from the tabs still reaches the posters; Right still moves between tabs.
- **Opening a title on a television focuses Resume or Play again.** In 2.1 the Plex home's tall top padding was still applied when the movie page first focused Play, then dropped away, which scrolled the page down and hid the button (the same symptom as 1.9.2). 2.1.2 applies the movie-page layout first, pins the page at the top, and focuses Resume or Play.

The installed 2.0.2 Android TV app works as-is; this is a server update.


## 2.1.1 -- 2026-11-26
Builds on 2.1 (schema stays 12; no database upgrade).

- **Signed-out TV shows only the sign-in screen.** In 2.1 the Plex-style home chrome (hero, For You / Recently Added / Libraries tabs, clock, left rail) was drawn on top of the phone-code sign-in card, so the code and most of the card were hidden. A signed-out television now hides that chrome and keeps the sign-in / password screens on top, fully reachable with the remote. The password button stays usable even after a sign-in-code rate limit.
- **Sign-in codes are requested once per screen.** The TV reuses the current code until it expires (or you tap Get a new code). The server also reuses a still-valid code for the same address and app. New codes are limited to 10 per address per 10 minutes, using the real client address behind a trusted proxy (CF-Connecting-IP, then X-Real-IP, then X-Forwarded-For). Password sign-in is not part of that limit.
- **The top menu bar matches the side menu.** The header on desktop, phone, and TV (the 2.1 tab bar on a television, and the top bar on other layouts) uses the same dark color as the left sidebar / slide-out menu, instead of the purple glass mix.

The installed 2.0.2 Android TV app works as-is; this is a server update.


## 2.1 -- 2026-11-26
Builds on 2.0.2. This is a schema 12 release. The first start after an update copies the current database to `data/media-server.db.pre-schema12` (mode 600) before applying the new tables.

- **Plex-style TV home.** On a television, the home screen uses a full-bleed backdrop of the focused title, with the name (a typographic logo when one is stored, otherwise large text), year, runtime, genres, rating, a short synopsis and cast, a slim icon rail on the left, pill tabs (For You, Recently Added, Libraries) and a clock. Focused posters are outlined and slightly enlarged. Desktop and phone layouts are unchanged.
- **Slide-out menu.** Left from the rows opens a rounded menu over a dimmed home screen: your profile (with Sign out), My Lists, Search, Home, a Libraries list, and Settings. Each library is shown as *Name / source* — the local share name, or the other server's name for a shared library. Up/Down move, OK selects, Right or Back closes the menu and returns focus. The 2.0.2 account / Sign out path still works.
- **Library sharing between Movinite servers.** In Settings > Sharing, an admin shares one or more libraries by creating a one-time link and code (48 hours, single use; only a hash is stored). The other server pastes the link, checks the fingerprint, and accepts. After that, the two servers authenticate with Ed25519-signed HTTP requests (this server's existing identity key). Pairing is one-way; share back with the same flow the other way. HTTPS is required for public addresses; plain HTTP is allowed only for a LAN address an admin types, for example `http://192.0.2.10:8099`.
- **Shared libraries** appear in the library list, search, home rows and the TV menu with the source server's name. Playback uses a short-lived ticket: the player streams directly from the owner when it can, or through this server when the owner is only reachable on the LAN (toggle per peer). The owner can cap quality and simultaneous streams, and can stop sharing at any time (tickets fail immediately). Downloads by the other server's users stay off unless you turn them on.
- **Android TV app.** The installed 2.0.2 Android TV app works as-is. The new layout and sharing are served by the server in the WebView, so you do not need a new APK for 2.1.


## 2.0.2 -- 2026-11-25
Builds on 2.0.1, plus easier sign-in on a television:

- **Sign in with a phone code, like Netflix.** The TV sign-in screen shows a 6-character code (no easily confused letters) and a QR code. Scan it with a phone that's already signed in to Movinite, or open the link and tap **Approve**. The approval page names the television. The TV picks up its own session for that person — no typing a username or password with the remote. Codes last about 10 minutes, work once, and new codes are rate-limited. You can still sign in with a username and password if you want.
- **The TV remembers the server and stays signed in.** After this, the session is refreshed while you use it (30 days from last activity, same cookie as other devices). Sign out is still in the menu.
- **Servers you've used are listed** on the sign-in screen, so you can pick one instead of typing the address again. On the local network the server also advertises itself (`_movinite._tcp`) for the Android app and other LAN tools. The first time you enter a server address in the 2.0 Android app still uses the typed field (see below). Manual entry remains the fallback.
- **The remote can move through the new screens** (Get a new code, Sign in with a password, Approve / Don't approve), with the same purple focus ring as the rest of TV mode.
- **The remote can reach Sign out.** Up from the first row of posters (or from Home in the sidebar) moves to the header. Left and Right walk search, poster sounds, the status pill and the account button in the top-right corner. OK opens the account menu; Up and Down move through My account, Settings, poster sounds and Sign out; Back closes the menu and returns to the account button. Settings > My account also has a Sign out button. The Sign out link at the bottom of the sidebar is reachable too.

**Android app:** the installed 2.0 app (`movinite-android-v2.0.apk`) already keeps the server address and the session cookie, so "stay signed in" works with this server release alone. It does **not** show the code-and-QR screen on first sign-in or after sign-out: when there is no session it opens the native username/password form and never loads the web page. First-run server discovery (listing Movinite servers on the LAN) also needs the app: the 2.0 Setup screen has no network discovery. A source patch for app 2.0.2 (TV loads the web sign-in when signed out; Setup lists LAN servers; remote-friendly) is included with this release. It is not a signed APK — use the 2.0 app until a signed 2.0.2 build is issued. Typing a password on the TV web page is still available as a fallback.

**Schema stays 11.** A `pair_codes` table is created on startup (`CREATE TABLE IF NOT EXISTS`); there is no migrate() snapshot and no `pre-schema12` file. Library sharing in 2.1 can still use schema 12.


## 2.0.1 -- 2026-11-25
Builds on 2.0, plus D-pad control of the video player on a television:

- **The remote can reach every player control, including the settings gear at the bottom right.** In 2.0, Left and Right while a film was playing often landed on the full-width seek bar and then only skipped ±10 seconds, so Quality, Subtitles, Audio and Full screen on the right of the bar were hard or impossible to reach. Any key now shows the controls. Left and Right walk the current row (the centre Play / Skip buttons, or every button on the bottom bar, including the settings gear). Up and Down move between the seek bar and the button row (and the close button above). While the seek bar is focused, Left and Right still skip ±10 seconds. OK activates the focused control. Each control shows a purple focus ring.
- **The settings menu is navigable.** Opening Quality / speed, Subtitles or Audio focuses the current option. Up and Down move through the list (Left and Right move between the speed chips). OK selects; Back closes the menu and returns to the gear. The controls stay up while the menu is open or any player control is focused, so the overlay no longer hides mid-adjustment.
- **Back and hidden-control shortcuts.** When the controls are hidden, Left and Right skip ±10 seconds and OK pauses or resumes (and the controls appear). Back with the controls shown hides them; Back again leaves the player and returns to the details page with Resume or Play focused.

No database schema change. This release does not need a new migrate() snapshot.



## 2.0 -- 2026-11-25
Builds on 1.9.2 (TV remote navigation, TV details focus and the 1920-wide TV layout), plus offline downloads in the Android app (schema 11):

- **Download films and episodes in the Android app 2.0.** People with the **Viewer + Downloads** role (and admins) get a **Download** button on detail pages in the app. Pick a quality each time (**720p** is suggested; 1080p and 480p are made by the server; **Original** only when the phone can play the file as-is), and the audio track when there are several. Downloads continue in the background with a notification, resume after a dropped connection, and use Wi-Fi only unless you allow mobile data.
- **A Downloads tab** replaces My List in the app's bottom tabs: storage used and free, your quota, what's downloading (with pause, resume and cancel), what's ready to watch offline (with resume position), and anything needing attention. My List is still there as a Home row and in the account menu. Browsers don't change.
- **Watch offline.** Downloads are stored encrypted inside the app and play in its own player (Media3/ExoPlayer) with subtitles and resume. When the server can't be reached, the app opens an offline screen after you unlock it with your fingerprint, face or screen lock, or a Movinite PIN you set. Watch progress made offline is sent to the server at the next sync.
- **Licences you can take back.** Each download carries a licence signed by the server key, tied to that phone's own key, valid **30 days** and renewed whenever the app syncs (on launch and every few hours). A download is deleted at the next sync when it's removed from the server, the person loses access to the library or the download role, or the device is removed. If the app hasn't reached the server for 30 days, or on sign-out, it removes the offline profile and every download. This is trust-based protection for family and friends, not studio-grade DRM, and the app says so.
- **Server-prepared versions.** 1080p, 720p and 480p are transcoded on the GPU (VAAPI, also Quick Sync or NVENC when that's what Transcoding uses, otherwise CPU), one at a time, and pause whenever anyone starts watching, like the 1.8 background jobs. A finished version is kept in `data/offline` and shared by everyone who picks the same quality, up to a cache size you set (200 GB by default; oldest removed first).
- **Quotas.** By default each person can keep **20 titles or 100 GB**, on up to **3 devices**; admins are unlimited. Change the defaults in **Settings > Downloads** or per person (**Limits**).
- **Settings > Downloads** (admin): turn downloads on or off, the limits, licence and offline sign-in windows, the cache, the preparation queue, and every person's devices and downloads with **Revoke** and **Remove device**.
- **My account > Devices & downloads**: see and remove your own download devices and downloads from any browser, to free quota.
- **Activity** records devices set up and removed, download requests, prepared, started, finished, deleted, revoked and failed, with a **Downloads** filter.

- **Android app 2.0** (`movinite-android-v2.0.apk`, versionCode 8, same signing key as 1.5, installs over it): the downloads, offline screen and player above, plus the TV changes from 1.9.1 and 1.9.2 (remote focus, Back for the TV web app, the Movinite wordmark banner for the Android TV home screen at mdpi and xhdpi, and, on televisions, WebView text zoom pinned at 100% with a wide viewport so 4K sets show the 1920-wide layout instead of a zoomed-in page). Signing out in the app removes all downloads and tells the server to remove that device.

**Schema 11.** `update.sh` saves a checked copy of the database to `data/media-server.db.pre-schema11` before migrating (and still makes its usual backup). Rolling back to 1.9 works; the new tables are ignored.

## 1.9.2 -- 2026-11-25
Builds on 1.9.1, plus TV details focus, a 1920-wide TV layout, and a TV home-screen banner (app patch):

- **Opening a title on a television focuses Resume or Play.** In 1.9.1, OK on a poster opened the details page, then spatial nav focused the first Similar movies card and scrolled the play buttons off the screen. Up from that row jumped to the search box. 1.9.2 focuses the primary action (Resume if you were part-way through, otherwise Play) and keeps that section in view. Up and down move through the details in order: buttons, then season/episode or album tracks and cast if they are there, then Similar movies. Up from Similar goes back to the buttons; left and right move between the buttons; up from the buttons, or Back, closes the details and returns to the poster you came from. Search is not a vertical-nav target unless you are already at the top of the page (the sidebar or the top bar). The same pattern applies to TV show and music album pages, and closing the player returns focus to Resume or Play.
- **TV layout is no longer zoomed in.** Some Android TV WebViews (especially on 4K sets) report a CSS viewport of 960×540 or treat a 1920×1080 UI as magnified, so posters looked huge and only a few fitted on a row. In TV mode the page is laid out at 1920×1080 and scaled to `window.innerWidth` (not physical pixels), and Home / Similar posters are sized so about seven or eight fit on a 1080p-wide row. The purple focus ring stays. In TV mode, movie posters prefer the high-res (w780) artwork so they stay sharp on a 4K panel (typical WebView DPR 2), falling back to the regular 500–600 px thumb.
- No database schema change. Settings and libraries are untouched.

The Android TV home-screen tile (the wide banner) is not a server change: the installed 1.5 app has no `android:banner` or Leanback launcher. A source-only patch (banner + WebView zoom settings) is staged for app 2.0.


## 1.9.1 -- 2026-11-25
Builds on 1.9, plus TV remote navigation for the web app (and the Android 1.5 WebView):

- **TV mode (D-pad / spatial navigation).** The Android TV remote could move around the chrome, but it skipped the library list and the movie rows: those posters live in a horizontal scroller, and the WebView's built-in D-pad nav jumps over overflow rows. Library tiles and poster cards are now explicitly focusable (`tabindex=0`). 1.9.1 detects a television (the Android app's `isTv()` bridge, common TV user-agent strings, or the installed app / an Android WebView on a large screen — including when the UA still says `Mobile`) and turns the arrows into spatial focus. Left and Right stay inside a poster row (the row scrolls as you go; the row's own < > buttons are not D-pad targets). Right from the sidebar enters the first poster or library tile; Down from a row heading enters that row. A large purple focus ring follows the selection; OK / Enter opens the focused item; Back closes the player, a dialog, or goes back a page. Hover-only overlays stay visible on the focused poster. The player arrows move between Play, seek, quality and the other controls (Left/Right still skip when the seek bar is focused).
- No database schema change. Settings and libraries are untouched.

## 1.9 -- 2026-11-25
Builds on 1.8.1, plus invites, roles, per-library access, a device list, and Settings > Activity (schema 10):

- **Roles and per-library access.** Every account is an **Admin**, a **Viewer + Downloads**, or a **Viewer**, and non-admins can be limited to picked libraries. A limited user never sees the other libraries anywhere: library lists, Home, search, collections, playlists, recommendations, and direct links all answer as if the titles do not exist. Existing accounts keep what they had (admins stay admins; everyone else becomes a Viewer with every library). Plain file downloads stay admin-only; offline downloads for Viewer + Downloads arrive with the Android app 2.0.
- **Invite people by email.** Settings > Users > **Invite**: their address, a role, the libraries, an optional note, and an expiry (24 hours, 3 days, **7 days** by default, or 30 days). The invite link works once; only a hash of it is stored. The person opens the link, sees who invited them and what they will get, and picks a username and password. Pending invites can be resent (a new link), copied, or revoked. Sending a new invite to the same address replaces the old one.
- **Invites from your own email.** Settings > Email: enter your **Gmail address and an app password** (Google requires 2-Step Verification; the tab links to myaccount.google.com/apppasswords) and a **From name**, prefilled with your name (or your Google account's name when Movinite knows it). Invites go out through smtp.gmail.com (STARTTLS) with your Gmail address as From and Reply-To, so people know who sent it. **Send test email to myself** checks it. Other providers work too (SMTP server, port, STARTTLS / SSL/TLS / none, username, From address). The password is stored encrypted on the server and never shown again or logged. Clear messages for a wrong app password (535), "app password required" (534), rate limits (421, retried with backoff), Gmail's daily limit, and unreachable servers. Up to **20 invites an hour and 100 a day**. Without email set up, on an error, or past the limit, you get the link and a **QR code** to share yourself.
- **Advanced: Connect Gmail.** The Google sign-in (OAuth, send-only permission) option is still there under Settings > Email > Advanced, for hosters who prefer it to an app password; it needs a Google Cloud project (see `docs/gmail-setup.md`).
- **Signed-in devices.** My account lists every browser and phone signed in to your account (device, address, last active) with **Sign out** per device or **Sign out all others**. Admins can do the same for any user, and turn an account off without deleting it. Session tokens are now stored hashed, and existing sessions keep working after the update.
- **Settings > Activity.** A **Now playing** strip (who, what, direct or transcoding, which device, progress; admins can stop a stream) above a timeline of sign-ins, failed sign-ins, plays, invites, account changes, and library and settings changes. Filter by person, kind, date, or text, and export CSV. History is kept 90 days by default (30, 180, 365 days, or forever); IP addresses are blanked after 30 days and failed sign-ins are kept 30 days. Everyone can see their own activity under My account. The old Scan activity tab is now **Scans**.
- **Sign-in lockout behind a proxy fixed.** Behind Cloudflare and a reverse proxy every visitor looked like the proxy, so a few wrong passwords from anyone locked everyone out for 5 minutes. Movinite now uses the real client address from trusted proxies (Settings > System > **Trusted proxies**, or `MS_TRUSTED_PROXIES` in `.env`). When a private address sends forwarded headers without being trusted, System shows a one-click **Trust** hint.
- **Server key.** The server creates its own Ed25519 identity key (`data/secrets/server_ed25519`, owner-only) with a short fingerprint like `MOVI-ABCD-EFGH-JKLM`, used to encrypt secrets at rest now and for offline sign-in and server-to-server sharing later.
- Python package `cryptography` is now required; `update.sh` installs it.

**Schema 10.** `update.sh` backs up the database to `data/media-server.db.pre-schema10` before migrating and keeps `data/secrets` in its backups. Rolling back to 1.8.1 works, but signs everyone out once (old releases can't read hashed sessions).


## 1.8.1 -- 2026-11-25
Builds on 1.8, plus music playback, volume fixes, and frosted-glass chrome:

- **Play and Shuffle are on the playlist list and the playlist page.** You could already add playlists in 1.7.6, and the detail page had Play / Shuffle, but the playlist list (the first place you land after creating one) had no play control — only a card that opened the page. Those buttons were also easy to miss, and on a phone a tap on a track often started a drag instead of playing. The list now has Play and Shuffle on each playlist, the detail page uses the same themed play and shuffle icons as albums, and each track has a play button that starts the playlist from that song, in playlist order. On touch screens the row is no longer a drag handle, so a tap plays. Shuffle still uses a copy of the list, so the page order does not change.
- **Mute and a volume control you can actually use.** The music player had no mute button, and M only muted the video player. On a phone the volume slider was hidden on the mini bar and sat on the very bottom row of the full now-playing screen, where it is hard to drag. The slider now sits with the play controls, with a larger hit area, in the purple theme. A mute button next to it remembers the last volume and shows a muted icon; M toggles mute while music is playing. On a phone the mini bar shows mute plus a vertical volume popover that opens above the bar, so you are not reaching the bottom edge.
- **Frosted-glass chrome.** The top status bar, the mini music player, and the phone tab bar use the same translucent purple glass, blur, border, and inset highlight as the Server status popup. The mini player is a floating glass bar so the list can show through; the volume popover and equalizer use the same tokens. The full now-playing screen stays a solid page.

No database schema change.



## 1.8 -- 2026-11-25
Builds on 1.7.9, plus a themed Server status panel and background-cache yield:

- **Themed Server status.** The header pill and dropdown use the purple theme: a glass-dark pill, CPU and RAM ring gauges, a purple sparkline with a soft fill, and bars that stay purple at normal use and shift amber or red when high. Outlined icons mark disks and background work. Disk names wrap in full (with a tooltip) instead of being cut off. Sizes at or above about 1 TB are shown in TB.
- **CPU and RAM icons.** The header status control uses clear 18px outlined chip and memory-module icons (same 24px stroke language as the library icons, in `#B07CFF`) each followed by a compact percent, on desktop and phone — for example a chip + "3%" and a stick + "1%". The full RAM figure (e.g. "3.6 / 379 GB") is in the tooltip and in the dropdown panel, not on the toolbar. The icons sit directly on the header with no rounded border, fill, pill container, or usage bars. Hover or an open panel adds only a faint purple underline and a soft icon glow; the control stays clickable. The old sparkline and mini progress bars are gone from the toolbar. The dropdown panel still has the same icons centred in its CPU and RAM rings, with usage bars and the RAM figure kept on one line.
- **Share used space.** Some network shares report free space equal to their total size, so the bar looked empty even though the label said the share was entirely free. Those shares are now marked as "used space is not reported" and the bar is left empty instead of pretending the disk is unused or full.
- **Transcoding vs background work.** When nothing is playing, the panel shows the card that is ready, for example "Idle · GPU (VAAPI)", not "CPU". Background subtitle, remux, and opening-clip jobs are listed separately as "Background: N jobs (…)", so a cache job is not mistaken for a viewer transcode.
- **Background jobs yield to play.** Pressing play immediately stops an in-flight subtitle extract, remux probe, or opening-clip prefetch (they used to run to completion and could delay the first picture by a few seconds while they held the NAS). New cache work already waited until the stream was idle; this also interrupts the job that is running.

No database schema change. This release does not need a new migrate() snapshot.


## 1.7.9 -- 2026-11-25
Builds on 1.7.8, plus faster first picture (schema 9):
- **2-second HLS segments** with matching keyframes, so the first clip is about a third as long to make and to download. ffmpeg only restarts if the player jumps more than 60 seconds past what is already made (was a 4-segment, 24-second window that would have been too tight at 2 seconds). The pause-when-ahead logic now uses 150 and 72 seconds rather than a segment count, so the NAS still gets the same break.
- **ffmpeg starts when the playlist is requested**, not when the first segment is asked for, so encoding overlaps the player's next request.
- **Subtitles are cached.** A library scan or a low-priority idle job extracts them once. At play time the player is served from the cache, or gets a "try again in a moment" (HTTP 202) so a full-file extract never races the first video encode on the NAS.
- **Remux cut points are computed in the background**, in small NAS-friendly chunks. A missing or odd keyframe no longer marks the file as permanently un-remuxable; the plan can be partial and is retried later. Play itself never waits on this probe.
- **Rotation and HDR colour info are saved at scan time** and reused on play. Opening a movie from its details page reuses the item already loaded, and play is no longer blocked on the decoder probe.
- **Opening-clip cache.** While the server is idle and nobody is streaming, it pre-makes the first ~6 seconds (three 2-second clips) at 1080p for recently added titles and Continue Watching resume points. Size is capped (Settings → Transcoding, default 2 GB, oldest clips removed first). A matching play copies those clips in and starts ffmpeg after them.
- **The GPU encoder is warmed** with two black frames after the service starts, so the first movie after a restart is not a cold start.
- **Versioned app files** (JS, CSS, logos, icons, the manifest) carry long cache headers, and the service worker precaches them. API and HLS responses are not cached.

update.sh still writes a full code+database tarball first. migrate() also writes `data/media-server.db.pre-schema9` (mode 600) before the new tables.


## 1.7.8 -- 2026-11-25
Builds on 1.7.7, plus:
- **Quality is capped to the device.** The player reports the screen's longer side times `devicePixelRatio` (and, when the browser supports it, a `MediaCapabilities` 4K / 2K decode check for HEVC and H.264). The server clamps the chosen or saved quality so a 1920×1200 tablet (for example a Lenovo Tab TB311FU) gets 1080p even if 4K was saved earlier. Direct play and remux are offered only when the file itself fits that cap and the decoder can play it. The quality menu and the player stats show the effective quality, for example "Auto-capped to 1080p". Settings → My account has a "Cap quality to this screen" switch (on by default) if you want to allow a higher quality on this device. The Android app is unchanged: its JS bridge has no MediaCodec list, so the cap uses the screen size and `MediaCapabilities` only.
- **Transcode pause works again after old segments are deleted.** ffmpeg is supposed to pause (`SIGSTOP`) when it is more than 25 segments ahead of the player, so the NAS and the GPU get a break. After the first few minutes of a long film, housekeep deletes segments older than the playhead, and `highest_done()` then started counting from a now-missing first segment and returned -1, so the pause never fired again (seen in the 25 Nov 2026 two-device 4K test around 8:50 AM MST). It now finds the remaining contiguous run. Re-fetching a segment that is already on disk also no longer resumes a paused ffmpeg.


## 1.7.7 -- 2026-11-25
Builds on 1.7.6, plus:
- **Two 4K transcodes stay on the GPU.** Playing two 4K HEVC 10-bit films at once could exhaust VAAPI surfaces (the ffmpeg log was only "ffmpeg exited"). The player then restarted the same GPU attempt, so the stats badge flipped between CPU and GPU, and a full-stage failure could drop the stream to CPU decode (or, after a later encode failure, park the card for 10 minutes for everyone). The hardware path now passes `-extra_hw_frames 64` and `-low_power 1` (the Arc A310 only exposes the low-power / VDENC encoder, which is also what Plex uses). HDR10 / HLG uses `tonemap_vaapi` when ffmpeg has the filter, otherwise `scale_vaapi`. A fallback is sticky for that stream, with the reason logged, and no longer disables the card for other devices. A later seek or playlist reload of the same stream resumes at the stage that actually works. The VM is unchanged (`hw_transcode` off, libx264).
- **Same account, two devices.** A transcode is limited per player (browser or app), not per login, so two devices signed in as the same user can watch at once. Switching title or quality on one device only replaces that device's session. There is a server-wide cap (default 4, change it under Settings > Transcoding or with `MS_MAX_TRANSCODES`). Hitting the cap is logged and the oldest idle session is evicted.
- **ffmpeg errors stay visible.** ffmpeg is run at loglevel warning, and when it exits with an error the last 50 lines of `ffmpeg.log` are copied into the journal with the session id before the session directory is deleted. Session destroy is also logged with a reason (idle, client close, replaced, cap, error, shutdown).
- **No more restart loops.** After an unexpected VAAPI/NVENC exit the same hardware stage is retried once (after a short backoff). If it fails again, that stream falls back stickily with the logged reason and does not bounce back to the failing stage.
- **Prefer direct play or remux, like Plex.** Auto quality no longer starts a 4K-to-4K transcode just because a 2K/4K quality was saved earlier. If the device can play the original codec, Movinite uses direct play or remux (copy the video, convert only the container/audio). HEVC (including 10-bit) in MKV/MP4 can now be remuxed to fMP4 when the player reports HEVC support (hls.js cannot play HEVC in MPEG-TS). Each player sends a device id and codec capabilities (HEVC MSE, Main10, MKV, AC3) with the playlist request, and those are logged.


## 1.7.6 -- 2026-11-25
Builds on 1.7.5, plus:
- **Themed now-playing chrome.** The equalizer and close (X) buttons in the full music player use the same rounded-square, purple-accent style and the outlined 24px-grid icon language as the 1.7.4 library icons. Previous and next are the same brightness (mirrored SVGs, shared colour and disabled opacity). A matching add-to-playlist button sits with them.
- **Top controls auto-hide.** In the full now-playing view, the top-right close button (and the rest of the top chrome: back, add, visualizer toggle, equalizer) fade out after about 3 seconds with no interaction. A tap or touch brings them back with a short fade. The mini player at the bottom of the screen keeps its close button visible.
- **Beat-reactive visualizer, mixed with the logo.** A radial frequency ring is drawn around the album art with `requestAnimationFrame`, using a Web Audio `AnalyserNode` tapped off the existing equalizer graph (one AudioContext, no second `createMediaElementSource`). The bars use a slowly rotating gradient in the theme purples (`#9637FA`, `#6A16C4`, `#D4BBFF`, magenta, indigo), with bass warmer and brighter, highs lighter, and a soft glow on the bars. A faint matching wash stays on the ring (not a busy page background). The art pulses on bass-energy beats. When a track has no artwork, a smaller transparent Movinite logo floats in the middle of the ring with no square tile. The animation pauses when the full player is closed, the tab is hidden, or the screen is off; it respects `prefers-reduced-motion`; and it can be turned off from the top chrome (saved on this device).
- **Playlists.** You can create, rename and delete playlists, add a track from a track list (plus button or long-press) or from now playing, remove and reorder tracks, and play or shuffle a playlist. Playlists are stored per user on the server (schema 8, `/api/playlists`, login required). A Playlists section is in the Music library (Albums / Tracks / Playlists) on phone and desktop. The migration takes a one-time snapshot of the database (`media-server.db.pre-schema8`, mode 600) before creating the new tables, and is safe to run more than once.


## 1.7.5 -- 2026-11-25
Builds on 1.7.4, plus:
- **Pinch to fill the picture on a phone.** In the video player you can pinch out to zoom the picture so it covers the whole screen (`object-fit: cover`) and pinch in to fit the whole picture (`contain`). The choice is remembered on this device. Fit / Fill is also in the Quality (gear) menu. The player tap layer no longer uses `touch-action: manipulation`, which was blocking pinch gestures in the Android WebView; double-tap left/right still skips 10 seconds.
- **Captions come up promptly and stay on.** Turning subtitles on used to wait for a `<track>` element that was often dropped when the HLS stream (or a quality change) replaced the video source, and the first ffmpeg conversion of an embedded track can take a while, so cues appeared late or vanished on seek. The player now fetches and caches the WebVTT (with the login cookie), paints a custom overlay, prefetches tracks when the film starts, and re-applies them after an HLS attach, a quality change, and on seek. A short "Loading subtitles…" hint shows until the file is ready.
- **Captions are see-through.** Native `::cue` and the custom overlay use a light translucent box (`rgba(0,0,0,0.25)`) and white text with a strong black outline, so they stay readable on bright scenes without the old opaque black caption bar. The custom overlay is the Android WebView fallback, because WebView often ignores `::cue` (and the cue backdrop).
- **Server status in the player is a glass panel at the top.** It sits under the title bar, centered, as a compact 2×2 grid (CPU and RAM with small bars, GPU/encoder status, and dropped frames) on a blurred translucent background, and still fades with the other controls so it does not sit on the title on a phone. The **GPU** badge stays the solid purple pill.


## 1.7.4 -- 2026-11-25
- **Outlined library icons in the purple theme.** The emoji used for Movies, TV Shows, Music and
  Other videos (and the share / this-server heading marks) are replaced by the outlined 24px-grid
  SVG set chosen from the 1.7.3 icon preview. They use `currentColor` and the theme accent
  (`--acc-text`, `--acc`) so they match the tab bar and the rest of the chrome. They appear in the
  Libraries tab (phone and desktop), the sidebar, library page headings, Settings -> Libraries,
  Scan activity, and the Add library type picker. Cache-busting is stamped `?v=1.7.4` (including
  `sw.js`) so phones pick up the new icons on the next load.


## 1.7.3 -- 2026-11-24
Builds on 1.7.1, and includes the unreleased 1.7.2 phone work, plus:
- **Fix match now really changes the poster when the movie's folder has artwork from an old match.** A poster.jpg
  next to a movie wins over the TMDB poster. When Media Server had saved artwork (poster.jpg + movie.nfo) for an
  earlier, wrong automatic match, that poster stayed after you fixed the match -- e.g. "Example Film (2013)" kept the
  poster of "Wrong Match" after being matched to the correct title. Now, when the folder's .nfo names a different TMDB film
  than the current match, the folder poster is set aside and the TMDB poster of the match is shown (cards, details
  page incl. the large poster, home rows, search). Matching back to the .nfo's film, unmatching, or a folder with no
  .nfo / a matching .nfo keep showing the folder poster as before. Nothing in the folder is changed.
  - New columns `items.art_poster` / `items.art_tmdb`; libraries from before 1.7.3 are checked once in the
    background after start (reads the small .nfo files only, skips shares that are not online).
  - Fix match re-reads the .nfo of every version and copy, so it takes effect at once.
- **Artwork saving replaces its own leftovers.** With "Save artwork" on (and the share allowed to write), a
  poster.jpg / fanart.jpg / movie.nfo that Media Server/Movinite itself wrote for a *different* TMDB film is
  rewritten for the current match even without "Overwrite". Files written by other tools are never touched.
- **Phone Libraries tab, kept simple.** The Collections, Recommended, Recently added and Top movies chips
  under each movie library are gone, so every library is just its card -- the same as TV, Music and Other.
  The list is still grouped under your share headings (Primary Server, Secondary Server, ...) and movie libraries
  still say how many films they hold (1,967 movies), not how many files.
  (Those two were already in 1.7. If the phone still showed a flat list and "2,022 items", it was keeping an
  older copy of the page; see cache-busting below.)
- **The mini music player no longer covers the last library.** On phones, every page leaves room for the
  player and the tab bar, so you can scroll Music (and anything else) fully into view.
- **The phone mini-player progress bar stays on the screen.** The bar used to be one crowded row, so on
  a 360–430 px phone the slider ran off the right edge and the end time disappeared. It is now two rows:
  title and controls on top, elapsed time, slider and total time on the row below, all inside the player.
  Dragging the slider still seeks. The full-screen video player's seek bar already fits the width of the
  phone. When Picture-in-Picture is available, the extra button used to push the last controls off the
  right edge on a 360 px screen; the time now sits on its own line under the seek bar so every button
  stays on screen.
- **Phones pick up an update the next time they load the page.** The page itself is never stored; `app.js` and
  `style.css` URLs include the version (`?v=1.7.3`); a request for an old URL (`?v=1.6`) is not cached, so the
  phone revalidates and gets this release. A small service worker (`/sw.js?v=1.7.3`) also fetches the page and
  those files from the network. After installing, use the Android app's **Reload** shortcut if the Libraries tab
  still looks like the old one; no new APK is needed (the app is a WebView of this page).
- **Previous and next match the purple theme.** The mini player's back and forward buttons were Unicode
  glyphs (often drawn as a default white or system emoji, so they ignored the theme colour). They are now
  the same SVG style as the rest of the app, in the purple accent, with hover, active and disabled states.
  The play button matches. The video player's skip-back / skip-forward buttons already used SVGs; their
  hover state now uses the same purple tint. Playback itself is unchanged.
- **Music equalizer.** The now-playing view (tap the artwork or title; on a computer the EQ button is also
  on the mini bar) opens a 10-band equalizer (32 Hz–16 kHz, ±12 dB) built with the Web Audio API, plus an
  on/off switch, a reset button, and presets: Flat, Bass Boost, Treble Boost, Vocal, Rock, Pop, Jazz,
  Classical, Dynamic and Custom. Dynamic is a loudness-style curve (+6, +5, +3, 0, −2, −2, 0, +3, +5, +6 dB)
  with a gentle compressor and modest makeup gain so it stays loud without clipping. Settings are saved on
  this device. The AudioContext starts on a tap so it works in the phone layout and the Android app. Only
  the music player is connected; video is left alone. Streams stay on this server, so hooking up the
  equalizer does not silence playback.


## 1.7.1 -- 2026-11-24
Builds on 1.7, plus:
- **Poster updates when you Fix match.** On a movie that needed review, picking the right TMDB film (Fix match or
  Accept suggestion) now refreshes the poster on the details page and on every card for that film. Two things were
  getting in the way:
  - The big details-page poster is loaded from `/api/items/{id}/poster-large`, a URL that did not change when the
    match changed, and the browser was told to cache it for a week -- so it often kept showing the old (or
    placeholder) image. The URL now includes the poster file (`?v=...`), so a new match is a new URL.
  - Only the file you had open was updated. A 1080p version of the same film, or the copy on the other share, kept
    the old match and the old poster. Fix match / Accept / Automatic / Use file name now apply to every version and
    copy of that title.


## 1.7 -- 2026-11-24
Builds on 1.6, plus:
- **Side menu grouped by network share.** Libraries are listed under a heading per share (its name, with the
  share's status dot on the heading); folders on the server itself get their own group, "This server". Each
  library stays separate -- nothing from two shares is merged into one library. A library only gets its own dot
  when its state differs from its share (e.g. its folder is missing). Same grouping on the phone Libraries tab
  and in **Settings -> Libraries**, where the arrows on a share's heading move the whole group and a library's
  arrows / drag and drop move it within its group. **Rename** on a share's heading changes the name shown (new
  `PUT /api/shares/{id}/name`); the share's address, login and write setting are not touched.
- **The same film on two shares is shown once** in the views that span libraries:
  - **Home page:** libraries of one type holding (mostly) the same titles -- at least half of the smaller one --
    are treated as mirrors and get ONE section, from the first of them (library order) whose share is online,
    marked "same films as <other library>". A library with different films keeps its own section.
  - **Continue watching, My List, search** (films, shows, episodes, albums): each title once.
  - **Watch progress is kept on every copy and version** of a title (both shares, 4K and 1080p), so it resumes
    wherever it is played; "Mark watched" does the same. On the first start of 1.7, existing progress is copied
    to the other files of the same title that have none (inserts only -- no existing row changes).
  - **A share goes offline:** those views switch to the copy on the share that is online; a details page on the
    offline share says so and **Play** uses the online copy.
  - "Same title" = the same TMDB film (+ edition, so a Director's Cut stays separate); unmatched films by title +
    year; episodes by show folder + season + episode.
- **Versions: highest resolution first.** Several files of one film in a library (e.g. `Heat (1995) - 2160p.mkv`
  and `Heat (1995) - 1080p.mp4`) are now ONE poster, always ordered 4K > 2K (1440p) > 1080p > 720p > SD, then
  bitrate, then file size; the poster opens and plays the best one. Same for the home rows (Recommended, Top
  movies, Recently added, genre rows used to pick the first file found), Similar movies, an actor's films and two
  files of one episode on a show page. Movie libraries count films, not files ("1,965 movies"; the files are in
  the tooltip); collections and genre counts too.
  - **Poster badge:** "4K" (or "2K") on 4K/2K films; "+1", "+2" when there are more versions (tooltip lists them).
  - **Version picker** on the details page lists the versions best first (resolution, codec, bitrate, size);
    picking one opens and plays that file as-is.
  - **When the best version is not played:** your saved player quality is a transcode size (e.g. 720p) -> the
    smallest version still at least that big is used (same picture, less work); or the server has no GPU 2K/4K
    transcoding and this browser can't play the 4K file as-is -> a smaller version it can play directly is used
    (a short note says which). With GPU transcoding on (the Arc server) the 4K file plays as before.
- Database: schema 7 (an index on `items.tmdb_id`; the progress copy above). No columns removed, nothing deleted.
  `update.sh --rollback` restores 1.6. The shares' write settings are unchanged.

## 1.6 -- 2026-11-24
Builds on 1.5.5, plus:
- **Version numbers:** two parts from now on (1.6, 1.7, ...); a third digit only for quick fixes (1.6.1).
  update.sh compares numerically (1.5.5 < 1.6 < 1.6.1), and picking the newest tarball uses `sort -V`, which agrees.
- **Libraries in your order.** Admins arrange the libraries in **Settings -> Libraries**: drag a row by its handle
  (desktop) or use the up / down arrows (touch screens and phones). One order for everyone; it is used in the side
  menu, the phone Libraries tab, the home page rows, Settings and the Android app (`GET /api/libraries`). New API:
  `PUT /api/libraries/order {"ids": [...]}` (admins).
- **Default order by type:** Movies, TV Shows, Other videos, Music (types `movies`, `tv`, `other`, `music`; any other
  type goes last). On the first start of 1.6 existing libraries are ordered that way (then by name). A library you add
  later goes right after the last library of its type (with none yet: just before the first library of a later type),
  without changing the rest of your order. Database: new `libraries.sort_order` column (added automatically).
- **Settings tabs** left to right: Libraries, Scan activity, Poster Sounds, Metadata, Transcoding, Users, My account,
  System. Viewers see Poster Sounds and My account in that order. Settings opens on the first tab you can see.
- **Share status dot.** Libraries on a network share (SMB / NFS) get a dot after their name in the side menu and on
  the phone Libraries tab: green online, amber slow or not answering, red offline (not mounted, folder missing, error),
  grey while the first check runs. Hover for details, e.g. "Share online · checked 12s ago" or "Share offline: share
  not mounted". Local-folder libraries get no dot. The server checks every 45 s in the background (and on demand,
  `POST /api/libraries/health`); each check lists the folder in its own thread with a 3 s limit, so a hung share can
  never stall the server, and `GET /api/libraries` now uses the cached result for share libraries (it used to touch the
  share on every request). The check never remounts anything; the existing share watchdog is unchanged.

## 1.5.5 -- 2026-11-24
Builds on 1.5.4, plus:
- **Artwork for TV shows.** *Save artwork to folders* now works for TV libraries: the show poster (`poster.jpg`),
  season posters (`season01-poster.jpg`, `season-specials-poster.jpg`), optional `fanart.jpg`, `tvshow.nfo` and
  episode thumbnails (`<file>-thumb.jpg`, new *Episode thumbnails* switch) go into each matched show's folder.
  Open it from **Settings -> Libraries -> Artwork** (all shows) or the new **Artwork** button on a show page
  (admins, desktop and phone) with **Write for this show**. Dry-run preview, never overwrites unless asked, and
  newly matched shows get artwork automatically when *Save automatically* is on (also after Fix match). Season
  posters cost one TMDB request per show. Your own `poster.jpg` in a show folder is kept on rescans.
- **Poster Sounds tab.** The interface sounds have their own Settings tab, *Poster Sounds* (for viewers too); My
  account links to it. The speaker button and account menu say "Poster sounds". Saved settings carry over.
- **Home page: Movies and TV only.** Continue watching and the Recently added rows (web, phone, Android app and the
  My List in-progress list) leave out music, home videos and other libraries. If that leaves the home page empty
  it points to Libraries.

## 1.5.4 -- 2026-11-24
Builds on 1.5.3, plus:
- **Sharper 2K / 4K in H.264 from HEVC, AV1 and VP9 films.** H.264 needs roughly 1.5-2x the bitrate of those codecs
  for the same picture, so the 1.5.3 cap (1.2x the source) made a 6.7 Mbps HEVC 4K film a soft 6.4 Mbps H.264
  stream. For such sources the H.264 average is now **1.8x the source**, at least **12 Mbps for 4K** and
  **8 Mbps for 2K**, and never above the profile ceiling (4K 25 Mbps / 2K 12 Mbps peak). Peak (`maxrate`) is
  1.25x the average and the buffer 2x the peak. Example, The Return of the King (HEVC 6.7 Mbps): 4K
  6.4 -> 12.0 Mbps average (15 peak), 2K 9.6 Mbps average (12 peak). H.264 sources, HEVC output and 1080p and below
  are unchanged. The GPU (VAAPI / QSV / NVENC) and CPU paths use the same numbers; the CPU fallback of a 2K/4K
  stream (1080p) no longer shrinks its rate a second time for wide-screen films.
- **Dropped frames in the player.** The see-through status pill (top right, shown with the controls) now ends
  with `Dropped N / total`: the video frames this browser dropped and showed since the stream started, amber
  from 1 %, red from 5 %. Everyone sees it (the CPU/RAM part is still only for people allowed to see server
  status). Many dropped frames mean the device or display can't keep up, not the server or network.
- **HLS segments start on time.** MPEG-TS segments used to start ~1.4 s after their playlist time (the muxer's
  default delay). They now start exactly on it (`-muxdelay 0 -muxpreload 0`), on every run after a seek too.
  HEVC (fMP4) segments and remux are unchanged.
- Tip for jumpy film playback: 24 fps films judder on a 30 Hz display. Use 60, 72 or 24 Hz (72 and 24 are smooth).

## 1.5.3 -- 2026-11-24
Builds on 1.5.2, plus:
- **Tidier library pages on phones** (<= 820 px, browser and Android app; the desktop is unchanged, checked
  pixel by pixel), laid out like the Plex app:
  - **Header:** the title and a grey count (`N of M` while filtered), then icons for search, filters (with a badge
    showing how many are on) and sort, plus a ⋯ menu for admins with *Select movies to tag* and *Scan library*.
  - **Categories** (All / Top / Collections / genres...) sit in one row you swipe sideways.
  - **Filter sheet:** a bottom sheet with chips for genres, decade, rating, tag and show (plus sort, and the view for
    music). *Apply* and *Reset* buttons; it closes on the backdrop, Esc, the Back button or a drag down.
  - Active filters show as removable chips, and the grid has 3 columns.
  - TV, music, smart and collection pages get the same header.
- **2K and 4K quality.** With hardware transcoding on, the player's quality menu adds *4K (2160p)* and
  *2K (1440p)*:
  - Only sizes up to the source are offered, never upscaled. A 3840x1600 scope film counts as 4K and stays
    3840x1600; 2K of it is 2560x1066.
  - On servers without a video card both entries are shown greyed out ("needs GPU transcoding") and the API
    answers 409.
  - The default quality is still 1080p or direct play.
  - **HEVC** is used when the device can play it (`hvc1` support, e.g. Safari, Edge, Android TV/phones with HEVC);
    otherwise H.264. HEVC is sent as fragmented-MP4 HLS, because hls.js can't play HEVC in MPEG-TS. If HEVC fails
    on a device, the player steps down to H.264 at the same size by itself, then to 1080p.
  - **Bitrates:** H.264 4K 25 Mbps / 2K 12 Mbps; HEVC 4K 16 Mbps / 2K 8 Mbps. They are capped at 1.2x the
    source's bitrate (minimum 6 Mbps), so a 7 Mbps 4K file is sent at about 8 Mbps instead of 25.
  - **HDR:** HDR10/HLG films are converted without tone-mapping, so colours can look flat. The player's status
    says so.
  - **Preliminary benchmark on the Arc A310** (a short read-only run; the full test is deferred): up to **6 x 4K, 10 x 2K or 12 x 1080p**
    simultaneous transcodes with >= 10 % headroom, in H.264 or HEVC, using about one CPU thread per stream.
    HEVC 10-bit/HDR10 decoding runs on the card. The full table is in the README.
- **Add library -> Existing connection.** When a share has already been set up, *Add library* offers *Existing
  connection* first. It lists the shares (server + share, the SMB username, which libraries use them; never the
  password), next to the usual *Folder* / *SMB* / *NFS* choices.
  - Pick one and press **Browse**: the folder picker opens straight on that share. There is no login to type.
  - Go **Up** to see every share on that server and browse any of them with the same login.
  - The password never comes back to the browser. The root mount helper reads it from the root-only credentials
    file, using the new helper actions `add-as`, `browse-as` and `shares-as`.
  - **The same share** (or a folder in it): the new library uses the existing mount; nothing is mounted again.
    The mount is removed only when the *last* library using it is deleted.
  - **Another share on the same server:** a new mount, and the helper copies the login into that share's own
    credentials file. Deleting either library never breaks the other.
  - Changing a login later (Edit share) applies to every library on that one share, not to copies made for
    other shares. A saved login can't be used for a different server.
  - Admin only (`GET /api/connections`; `/api/browse` and `POST /api/libraries` accept
    `{"type": "existing", "share_id": N, "remote": "//server/share"}`).
  - Listing the shares of a server needs `smbclient` on the server, as before; if it is missing, type
    `//server/Share` in the Share field.
- No database schema change. Rollback works as before.

## 1.5.2 -- 2026-11-24
Builds on 1.5.1, plus:
- **Hardware transcoding on a video card.** Videos that have to be converted (HEVC, 10-bit, AVI, ...) can now be
  encoded on the GPU: **VAAPI** (Intel incl. Arc, AMD), **Intel QSV** and **NVIDIA NVENC**. Each stream first tries
  the full GPU path (GPU decode + scale + H.264 encode; phone videos are rotated on the GPU), then CPU decode +
  GPU encode, and finally the CPU (libx264, as before). The switch happens by itself within a few seconds (a run
  that exits without output, or makes no segment in 20 s) and is written to the log; after a stream had to go all
  the way back to the CPU that method is paused for 10 minutes. Same 6-second HLS segments, qualities and seeking.
- **Settings -> Transcoding (admins):** Hardware transcoding = Auto / Intel QSV / VAAPI / NVIDIA NVENC / Off (CPU),
  which video card to use, the detected cards (PCI id, driver, render node, methods; e.g. the Matrox BMC chip shows
  "no video encoder"), a **Test** button per method (a 2 s 1080p -> 720p encode, shows passed + fps or the ffmpeg
  error and the fix), **Scan for video cards again**, what is in use now, who set it up (install / first start /
  you) and the last fallback. Auto tries VAAPI, then QSV, then NVENC. New admin-only API: `GET/PUT /api/hw`,
  `POST /api/hw/test`, `POST /api/hw/scan`.
- **GPU badge:** while a stream runs on the card the server-status pill shows a purple **GPU** badge (a purple ring
  around the dot on phones), the status popover gets a "Transcoding: GPU VAAPI - 1 stream" row, the player's status
  pill shows GPU, and Settings -> System lists each stream's encoder.
- **install.sh** (new step 7) scans for video cards (sysfs / lspci, /dev/dri, nvidia-smi), installs the drivers best
  effort -- Intel: intel-media-va-driver-non-free (or intel-media-va-driver), vainfo, libvpl2, libmfx-gen1.2; AMD:
  mesa-va-drivers, vainfo; NVIDIA: a hint to install the driver if nvidia-smi is missing -- adds the service user to
  the video + render groups, runs a test encode and saves the first method that works (or Off) in Settings. It never
  fails the install. The logic lives in the new `hwsetup.sh` (shared with update.sh).
- **update.sh** does the same scan only when nothing is saved yet; a value saved by install or in Settings is never
  changed ("kept your setting"). Servers updated with an OLDER update.sh (1.5.1 and before, e.g. now) get the scan at
  the **first start of 1.5.2** instead (no package installs then; a machine that already has the VAAPI driver).
- Machines without a video card (the VM) stay on the CPU exactly as before (setting saved as Off).
- Verified on the real Arc A310 (ffmpeg 6.1.1, iHD 24.1): VAAPI full and CPU-decode paths, incl. a 4K60 phone video
  (rotated) -> 1080p using ~2 s of CPU per 30 s of video instead of ~70 s with libx264. Two fixes came from that:
  single-threaded GPU decoding (otherwise the last ~15 frames failed at the end of a file) and GPU rotation.
- `MS_HWACCEL` in .env (decode-only, experimental since 1.0) is superseded by the setting; it is still honoured on
  the CPU path. No database schema change (three new rows in settings). Rollback works as before.

## 1.5.1 -- 2026-11-24
Builds on 1.5.0, plus:
- **Phone layout like the Plex app.** On phones and small tablets (<= 820 px, browser and Android app) the menu
  button is replaced by a fixed **bottom tab bar** (icon + label, 62 px + the phone's safe area): Home, Libraries,
  Search, My List, Settings (Account for non-admins); the active tab is Movinite purple. It hides while the player is
  open (back when the film is minimised to PiP or closed); the audio bar, PiP chip and messages sit above it.
- **Slim top bar on phones:** M logo, a search icon (opens the Search tab, which has its own search box), the
  server-status dot (tap = CPU / RAM, as before) and a round avatar with your initial. Tap the avatar for
  My account, Settings, Interface sounds on/off and Sign out (closes on a tap outside, Esc / Back or navigation).
- **New Libraries tab** (each library with its item count, plus Collections / Recommended / Recently added / Top
  movies) and **My List tab** (Continue watching + Watched, newest first) backed by the new `GET /api/mylist`
  (signed-in users, 401 otherwise; it shares the continue-watching query with /api/home).
- **Home rows on phones:** bold 21 px titles with a ">" that opens the full list, the library (or library + count)
  in gray underneath, about 2.3 posters across (swipe), 8 px rounded posters, title + year under each poster, a thin
  rounded progress bar inset at the bottom and a check in a dark square for watched films.
- **Row arrows:** hidden on phones under 600 px wide (swipe instead), small (34 px) and subtle on tablets
  (600-820 px). In 1.4.9 they were 44 px on phones; this follows the Plex layout you asked for.
- **Desktop unchanged** (pixel-compared against 1.5.0: only the version label differs).
- **Android app 1.5** (`movinite-android-v1.5.apk`, versionCode 6, same package + signing key, installs over 1.4):
  the native Sign in screen now matches the web sign-in page -- the full Movinite logo with the MOVINITE wordmark
  (300 dp, in the card), the purple glow on near-black, the translucent card with the purple border, the same
  fields (purple border when focused) and the full-width purple button; max 380 dp wide on tablets / landscape.
  Back closes the phone account menu. Gear (Server settings), PiP and rotation unchanged. Launcher icon / splash
  stay the M mark without wording.
- No database change; install.sh / update.sh unchanged. Update and rollback work as for 1.5.0.

## 1.5.0 -- 2026-11-24  (Movinite)
Builds on 1.4.13, plus:
- **New name: Movinite.** The web app, sign-in page, browser tab, home-screen icon, installer / updater messages and
  the Android app are now called Movinite and use the official Movinite logo: the full logo on the sign-in page,
  a compact M + MOVINITE logo in the menu, the M mark in the phone top bar, and the M as favicon (16/32/48 + .ico),
  Apple touch icon and installable-app (PWA) icons (incl. a maskable one). The app can be added to a phone's home
  screen. **Behind the scenes nothing is renamed:** the service is still `media-server`, the folder
  `/opt/media-server`, the port 8099, the tarball `media-server-verX.Y.Z.tar.gz`, so updates and rollback work as before.
- **Purple theme.** The accent colour is the logo's purple (#9637FA); buttons are #8424EA with white text (6.1:1,
  WCAG AA), purple text on the dark panels is #B07CFF (>= 5.9:1). Warnings and errors stay amber / red.
- **Browse a share's folders in Settings -> Libraries.** Add library -> SMB / NFS / Local folder now has a
  **Browse** button: after entering the share login it lists the server's shares, then the folders (with the number
  of videos in each), and you click through and **Select** the media folder instead of typing the sub-folder.
  Wrong password, unreachable server, missing share and "access denied" are shown as plain messages, with
  "Edit the login" / "Try again". Edit library has the same browser ("Change folder", rescans afterwards).
  Works on phones (full-screen sheet, big rows) with the see-through look. The library type is suggested from the
  folder name (Movies / TV Shows / Music). Admin only; the login is never logged or sent back; ".." and other
  escapes are refused; browsing never changes existing mounts. SMB is browsed with `smbclient` (new dependency,
  installed by install.sh and, best effort, by update.sh); NFS (and SMB without smbclient) via a temporary read-only
  mount by the mount helper.
- **Turn the phone sideways = full screen.** While a film plays on a phone or tablet, turning it sideways makes the
  player full screen and turning it upright leaves full screen. If the browser refuses full screen without a tap,
  the player fills the screen anyway and the next tap makes it real full screen. Leaving full screen by hand is
  respected until the next rotation. Never on desktop.
- **Android app 1.4** (`movinite-android-v1.4.apk`, installs over 1.3, same signing key): called Movinite, purple,
  the M logo (no wording) as launcher icon (adaptive + themed), on the Sign in screen and the splash. While the player
  is open the app follows the phone's rotation: sideways hides the status and navigation bars (immersive full
  screen), upright brings them back.
- No database change. Updating from 1.4.12 or 1.4.13 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.13 -- 2026-11-24
Builds on 1.4.12, plus:
- **New bottom control bar in the player.** The browser's own controls are replaced by the player's bar, so Quality,
  Subtitles and picture in picture sit at the bottom as their own buttons (not inside the ⋯ menu):
  - left: play/pause, -10 s, +10 s, volume / mute (remembered), current / total time;
  - right: **Quality** (gear + current choice, e.g. "Original" or "720p"; the menu also has playback speed
    0.5×-2×), **Subtitles** (CC; lit while subtitles are on; language codes shown as names, e.g. "English (en)"),
    **Audio** (only for films with more than one audio track), **PiP**, **Full screen**;
  - above them a seek bar with the buffered range, a draggable knob and the time under the mouse. Seeking works for
    direct play, remux and transcoded (HLS) streams and saves the resume point.
  - The top bar keeps only close and the title.
- **See-through look.** No solid bar: a soft gradient from clear to 45% black at the very bottom, buttons as
  translucent blurred circles / pills with white shadowed icons (like the status pill and the round skip buttons),
  menus as frosted glass, and text shadows so labels stay readable on bright scenes.
- Everything fades with the overlay ~3 s after the last tap / mouse move / key, and stays while a menu is open, while
  dragging the seek bar or while paused. A click beside an open menu just closes it. Esc closes a menu first.
- Subtitles move up above the bar while it shows and drop back when it fades.
- Works in full screen, on phones (compact icons, 44 px targets, menus as bottom sheets) and in the Android app
  (hidden in Android's PiP window). New key: m = mute. The empty status label no longer shows as a dark dot.
- No database change. Updating from 1.4.11 or 1.4.12 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.12 -- 2026-11-24
Builds on 1.4.11 (on-screen skip buttons and the see-through status pill), plus:
- **The player's top bar fades away too.** The close button, the title, the Original / quality picker, the audio and
  subtitles pickers and the full-screen button now float over the picture and fade out together with the round
  buttons and the status pill: about 3 s after the last tap, mouse move or key press while the film plays. They
  come back on a tap, a mouse move or any key, and stay while the film is paused. The fade is smooth, and hidden
  controls can't be clicked by accident, so a tap on the picture always just brings them back. Works the same in
  and out of full screen, on desktop and on phones.
  - The bar stays up while you use it: while a picker's list is open or focused, or while the mouse rests on the bar.
  - On desktop the mouse pointer disappears with the controls and comes back when you move the mouse.
  - The see-through status pill sits just under the bar, whatever its height (it wraps to two lines on phones).
- **Picture in picture.** A new PiP button in the top bar (or the P key) pops the film out into a small
  always-on-top window (Chrome, Edge, Safari, Chrome on Android).
  - The player steps aside so you can keep browsing the library. A small bar at the bottom right shows what's
    playing, with **Back to player** and **✕** (stop and close).
  - Closing the PiP window with its own buttons brings the full player back. Closing the player, or starting
    another film, ends PiP cleanly.
  - Playback, the resume point and transcoded (HLS) streams keep working in PiP. Interface sounds stay silent while
    a film plays in PiP, and the player's keyboard shortcuts leave the page alone while you browse.
  - Firefox has no PiP option for web pages. There the button explains Firefox's own PiP (Ctrl+Shift+], or
    Cmd+Option+Shift+] on a Mac, or the PiP toggle on the video). Where PiP isn't possible at all, the button is hidden.
  - In the Android app (v1.3 or later) the button uses Android's own picture in picture, and pressing Home while a
    film plays does the same. Older app versions simply don't show the button.
- No database change. Updating from 1.4.10 or 1.4.11 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.11 -- 2026-11-24
- **On-screen skip buttons in the player.** Tap (or click) the picture while a film plays and three large round
  buttons appear in the middle: **↺ 10** (back 10 s), **Play/Pause** and **↻ 10** (forward 10 s). They are
  see-through (dark glass), at least 64 px on phones and 76-92 px on bigger screens.
  - The buttons, the browser's seek bar and the title bar fade out on their own after about 3 s of playback.
    Tap again to hide them sooner. They stay up while the film is paused. Moving the mouse over the picture also
    shows them.
  - Tapping a button never also pauses or hides the film.
  - **Double-tap** the left or right side of the picture to jump back or forward 10 s, YouTube style. A "−10s" or
    "+10s" bubble shows the jump, and quick repeated taps add up ("+20s", "+30s").
  - Skipping works for direct play and for transcoded (HLS) streams, and the resume point is saved right away.
  - Keyboard: Left/Right (or J/L) = ∓10 s, Space (or K) = pause/play, F = full screen, Esc = close (Esc only
    leaves full screen when the film is full screen).
- **See-through server status in the player.** A small translucent pill at the top right of the picture shows
  "CPU x% · RAM used/total GB" (amber/red when busy). It appears and fades together with the buttons. It reuses
  the top-bar status check (every 4 s), so the player adds no extra server requests, and it stops when the player
  closes. It follows the existing "Show server status" setting.
- **Full screen keeps the buttons and the status.** The new full-screen button (top right of the player, or F)
  makes the whole player full screen instead of the bare video, so the overlay is still there. On phones it also
  turns to landscape where the browser allows it. This works in the Android app too.
- Interface sounds stay silent while a film is open.
- No database change. Updating from 1.4.10 keeps all data; `update.sh --rollback` restores the previous version.
  The share's write setting is unchanged.

## 1.4.10 -- 2026-11-24
- **Settings cards on phones read cleanly.** In 1.4.9 a value made of several parts was squeezed into narrow
  side-by-side columns that broke mid-word. That affected a library's Source (share, "mounted" badge and folder),
  Last scan (time and result) and Auto scan (interval and next run). Now:
  - **Multi-part or long values** get their label on top, use the full card width, and stack their parts
    underneath: share, then badge, then folder; "4 h ago", then "added 1, updated 0, ..."; "Every 6 hours", then
    "next in 2 h". Short values (Type, Items, Role, Created) keep the label on the left and the value on the right.
  - **The badge** is a compact pill that never wraps: "mounted · writable" / "mounted · read-only" (was
    "mounted (writable)").
  - **Paths and share addresses** wrap only after a "/" (or at a hyphen), never inside a folder name. This covers
    the library folder, the share and the System data folder. Previously library paths and System values were
    allowed to break anywhere.
  - **Action buttons** sit in a tidy grid of 44 px buttons: Scan / Full rescan, Remount / Credentials, Artwork /
    Edit. Remove (and Delete for users) is on its own full-width row at the end. The Users and Metadata buttons
    are tidied the same way.
  - Checked on every card table: Libraries, Metadata > Libraries, Users and System > Active transcodes, plus the
    System details. Tested at 360, 390 and 430 px with an SMB and an NFS share library.
  - The desktop table is unchanged apart from the new pill text.
- No database change. Updating from 1.4.8 or 1.4.9 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.9 -- 2026-11-24
- **The ⋯ menu on the movie page is for admins only.** Non-admin users no longer see the button, so they have no
  Download file and no File info. Play, Mark watched, the description, cast and similar movies are unchanged.
  The server enforces this too:
  - Downloading a file (`/api/items/{id}/file?download=1`) now needs an admin (403 otherwise). Streaming for
    playback is unchanged.
  - Non-admins no longer get the file name; the folder and path were already hidden from them.
  - Fix match, Home rows, tags and settings already required an admin.
- **< and > row buttons on phones and tablets too.** They are 44 px touch targets placed just inside the screen
  edge and centred on the posters. They light up while pressed, with no "stuck" hover, and are hidden when a row
  fits. Swiping the rows still works and keeps the buttons in step.
- **Mobile-friendly Settings.** On narrow screens (820 px and below):
  - **Tab bar:** the tabs sit on one line that you can swipe sideways (no wrapping), each tab is at least 44 px
    tall, the open tab is scrolled into view, and the edges fade where there are more tabs.
  - **Panels** (Libraries, Scan activity, Metadata, My account incl. Sounds, Users, System) use one column, with
    full-width inputs (16 px text, so iPhones don't zoom in).
  - **Tap targets:** every button, input, checkbox row and switch row is at least 44 px. The checkbox labels can
    be tapped.
  - **Tables** (libraries, users, metadata, transcodes) become one card per row, with each value labelled.
  - System details are stacked with long paths wrapping, so nothing needs sideways scrolling. Tested at 360,
    375, 390 and 430 px wide.
  - Non-admins only see the My account tab; before, there was a Libraries tab that just showed My account.
- No database change. Updating from 1.4.7 or 1.4.8 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.8 -- 2026-11-24
- **Interface sounds.** Short, quiet sounds made in the browser (Web Audio; no sound files):
  - **Hover:** a soft tick when the mouse moves onto a poster or you Tab to one. Its pitch varies a little each
    time, and when you sweep quickly across a row you get at most one tick every 70 ms. Moving around inside the
    same poster stays silent.
  - **Select:** an airy whoosh and a two-note chime when you open a movie (click or Enter).
  - **Play / Resume** (and the quick-play button on posters): a soft low thump and a rising three-note tone.
  - **< and > row buttons:** a quick swish, up for > and down for <.
- **Never during playback:** no sounds play while the video player is open.
- **On by default at a low volume (30%).**
- **Speaker button** in the top bar, next to the server status: one click mutes or unmutes. A chime confirms
  that sound is back on.
- **Settings > My account > Sounds:**
  - Interface sounds on/off.
  - Separate switches for hover sounds and for select sounds (select also covers play and arrows).
  - A volume slider.
  - A Test button.
  - Settings are saved for each user in that browser.
- **Browser rules:** browsers only allow sound after you click or press a key, so the audio starts at your first
  click or key press (for example signing in). Before that nothing is played and no errors are shown.
- **Phones and tablets:** no hover sounds, and tap sounds are off by default. You can turn select sounds on in
  Settings.
- No database change. Updating from 1.4.6 or 1.4.7 keeps all data, and `update.sh --rollback` restores the
  previous version. The share's write setting is unchanged.

## 1.4.7 -- 2026-11-24
- **330 px posters on Home.** Every Home row (Continue watching, Recommended, Recently released, Recently added,
  Top movies, genre rows) shows posters 330 px wide on large windows (from about 1600 px; was 150 px). They shrink
  with the window: about 297 px at 1440, 227 px at 1100, 156 px on a phone (was 120). TV rows with landscape
  pictures grow too (up to 440 px, was 240). The 500 px TMDB posters already cached are used, so they stay sharp.
  The < > buttons stay centred.
- **Posters pop out on hover.** With a mouse, a poster grows a little (8%), lifts, gets a bigger shadow and a soft
  gold glow, brightens slightly, and fades in the title, year and TMDB score plus the play button. The animation
  takes 0.2 s. Rows have extra room so the enlarged poster isn't cut off, and the posters next to it don't move.
  It works everywhere posters appear: Home, the Movies grid, Collections, Similar movies, actor pages and search.
- **Keyboard:** posters can be reached with Tab and get the same pop-out; Enter opens the movie.
- If "reduce motion" is turned on in the operating system, posters just get the highlight without moving. Phones
  and tablets have no hover effect; tapping a poster opens it as before.
- No database change. Updating from 1.4.5 or 1.4.6 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.6 -- 2026-11-24
- **Bigger movie details page.** All sizes are on-screen widths:
  - **Poster: 550 px** on large windows (from about 1600 px wide; 1.4.5 maxed out at 340 px). It shrinks with
    the window (about 495 px at 1440, 380 px at 1100) so the title and description still fit beside it; phones
    get about 270 px, centred (was 250).
  - **Description: 19 px** text with 1.6 line spacing (was 15.5 px). Tagline 17 px and Directed by / Written by
    16 px (were about 14 px); title up to 38 px (was 28). Phones: 17 px description.
  - **Cast photos: 186 x 279 px** (was 124 x 186, so 1.5x), same portrait style and < > buttons; 130 px on phones (was 100).
  - **Similar movies posters: 330 px** on large windows (was 215), shrinking on smaller ones (about 297 px at
    1440); about 170 px on phones. The < > buttons stay centred.
- **Sharper artwork for the bigger sizes.** The details poster now uses TMDB's 780 px-wide poster (the cached one is
  500 px). It is downloaded the first time a movie's page is opened and then kept in `data/thumbs`; the 500 px
  poster shows until it arrives, or if TMDB can't be reached. Cast photos use TMDB's 632 px-tall image (was 185 px
  wide); photos cached by 1.4.3-1.4.5 are upgraded the first time they are shown (old ones stay if TMDB is down).
  About 150 KB extra per movie page and 40 KB per actor, only for pages people open.
- No database change. Updating from 1.4.4 or 1.4.5 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.5 -- 2026-11-24
- **Cleaner movie details page.** The "File & playback" section and the "Admin" card are gone from the page.
  Their actions moved into a small **...** (more) button next to Play / Mark watched. It opens a menu with:
  - for admins: **Fix match** (with a small "Needs review" badge when the match is flagged, plus "Accept
    suggestion" / "Match looks right" when they apply), **Home rows**, **+ Tag**, **Artwork settings**
  - for everyone: **Download file**, **TMDB**, **File info**
  **File info** opens a small window with the file name, folder, size, container, resolution, video and audio
  codecs, subtitles, bitrate and whether it plays directly or is converted. Other users see only Download, TMDB and
  File info. The menu works with the keyboard (Enter / arrow keys / Esc) and opens as a sheet at the bottom on phones.
  The same applies to TV episode, video and music track pages.
- **Bigger Similar movies posters:** about 215 px wide on a large screen (was 150), still with the < > buttons;
  about 155 px on a phone (was 120). The Cast row keeps its size.
- Fix: the resolution label uses the width as well, so a 1920x800 widescreen film shows 1080p (was 720p).
- No database change. Updating from 1.4.3 or 1.4.4 keeps all data; `update.sh --rollback` restores the previous
  version. The share's write setting is unchanged.

## 1.4.4 -- 2026-11-24
- **Rows scroll with < and > buttons instead of a sideways scrollbar.** Every horizontal row (Home rows,
  Recommended, Cast, Similar movies, ...) has round < and > buttons in the middle of the posters, left and right.
  Each click moves one screen-width of posters with a smooth slide. < is hidden at the start, > at the end, and
  both when the whole row fits. The scrollbar is gone. Keyboard: Tab to a button and press Enter, or use the
  Left/Right arrow keys on a row. Phones and tablets keep swiping (the buttons are hidden on touch screens).
- **Blurred background on the movie details page.** The movie's backdrop (or its poster if it has none) fills
  the whole page behind the details, softly blurred and darkened so text stays readable. It stays in place while
  you scroll, and goes away when you leave the page. Movies with no artwork keep the plain dark background.
- **Bigger poster on the details page:** about 330 px wide on a large screen (was 240), scaling down on smaller
  windows; on a phone it is centred above the title (about 250 px, was 150). Same 2:3 shape, sharp image.
- No database change. Updating from 1.4.2 or 1.4.3 keeps all data; `update.sh --rollback` restores the
  previous version. The share's write setting is unchanged.

## 1.4.3 -- 2026-11-24
- **Clicking a movie opens its details page instead of playing.** This applies everywhere: Home rows, Continue
  watching, the Movies grid, Collections, search and the new actor pages. Hovering a poster shows a small round
  play button for quick play (it resumes where you stopped); phones and tablets just open the details.
- **New details page layout:**
  - backdrop, poster, title, year, age rating, runtime, genres, TMDB score and tagline
  - big **Resume from mm:ss** / **Play from start** (or **Play**) buttons, plus Mark watched
  - "Directed by / Written by", then the description
  - **Cast**: the top-billed actors (up to 20) with photo, name and character, scrolling sideways. Click an actor
    (or the director / writer) to see the other movies in your library they are in
  - **Similar movies** from your library: TMDB's recommendations first, then the same collection, then movies
    sharing the most genres. Each one says why, and clicking it opens its details
  - **File & playback** (resolution, codec, audio, subtitles, download) collapsed at the bottom
  - an **Admin** box with Fix match, Home rows, + Tag, Artwork settings and the TMDB link (admins only)
- **Cast & crew from TMDB.** They are read in the same details request as categories (no extra calls). After
  updating, the background pass runs once more for movies you already have; the top bar shows "Fetching cast &
  details". It takes about one request per movie, 2-4 minutes for 2,000 movies, and can be resumed. Pages work
  during the pass and say the cast is on its way. Actor photos are downloaded the first time someone opens a
  page that shows them, then served from the local cache.
- Database schema 6 (people, movie_cast, movie_crew). Updating from 1.4.x keeps all data;
  `update.sh --rollback` restores the previous version and database. The share's write setting is unchanged.

## 1.4.2 -- 2026-11-24
- **Server status in the top-right corner** of every page: live CPU % with a small sparkline and RAM used/total
  with a bar (e.g. "CPU 12% · RAM 6.2/31 GB"). Green normally, amber from 60% CPU / 75% RAM, red from 85% / 90%.
  Refreshes every 4 s and stops while the browser tab is hidden. Sits next to the scan pill without
  overlapping; on a phone it shrinks to a coloured dot.
- Hover (or click to keep it open) for details: CPU overall and per core, load average, memory and swap,
  free space on the data disk and each mounted share, uptime, active streams and running ffmpeg processes,
  and the media server's own memory.
- New `GET /api/system/status`. Reads /proc directly (no new dependencies); a small sampler refreshes the
  numbers every 2 s only while someone is watching and every client shares the same cached result.
- Admin-only by default. Settings > System > **Show server status to all users** lets everyone see it.
- No database schema change; nothing else changed.

## 1.4.1 -- 2026-11-24
- Home is reorganised. Order: **Continue watching** (only when something is part-watched), **Recommended for
  you**, **Recently released**, **Recently added**, **Top movies**, then the genre rows. Every row has
  "See all"; the same lists are tabs on the Movies page (All movies / Recommended / Recently released /
  Recently added / Top movies / Collections).
  - Continue watching: movies (and episodes) you started but did not finish, most recent first, with a
    progress bar and "N min left"; clicking a poster resumes where you stopped.
  - Recommended (per user): built from your watch history -- TMDB's "people who liked this also liked" list
    for the movies you watched, shared genres and collections, weighted toward what you watched most recently,
    plus the next film of a franchise after you finish one ("Next in The Matrix Collection"). Each poster says
    why ("Because you watched Heat"). Finished and started movies are left out. With no history yet it shows
    well-known, highly rated movies mixed across your top genres. The list is cached and only changes when
    you watch something, the library changes, or the day changes.
  - Recently released: newest TMDB release date first, last 2 years, never future dates (topped up with the
    next-newest when the library has fewer than 12 recent films).
  - Recently added: newest additions to the library.
  - Top movies: TMDB score weighted by number of votes (IMDb's formula, m = 500 votes, at least 50 votes), so a
    film with three 10/10 votes does not top the list; unreleased films are left out.
- Admins: "Home rows" on a movie page pins a movie to Recommended or Top movies (always include, shown first)
  or keeps it out; "Automatic" undoes it.
- TMDB recommendations are read in the same request as the 1.4 categories (no extra calls). After updating,
  the background "Fetching categories" pass runs once more: about one request per movie, 2-4 minutes for
  2,000 movies, resumable. Rows work right away and get more personal when it finishes.
- Fix: closing the player when a stream never started no longer resets the movie's resume position.
- Database schema 5 (movie_recs, home_pins, rec_cache). Updating from 1.3.x or 1.4 keeps all data;
  `update.sh --rollback` restores the previous version and database.

## 1.4 -- 2026-11-23
- Movie categories. For every matched movie Media Server now keeps its TMDB genres, collection / franchise
  (e.g. "The Matrix Collection"), age rating (your TMDB language's country, else US), runtime and TMDB score.
  - Right after the update, genres work at once (built from what is already cached, no TMDB calls). The rest
    is fetched in the background: one TMDB request per movie (posters are already cached), at most 20/s with
    4 lookups at a time, resumable across restarts. The top-bar pill and Settings -> Scan activity show
    "Fetching categories ... done / total".
  - New matches get the categories straight away; Fix match choices are kept exactly as they are.
- Movies page: a **Movies / Collections** switch and a category bar.
  - Genre chips with counts -- pick several to narrow down (movies that have all of them); counts follow
    what you picked. Decade, age rating and tag menus. **Clear** resets them. Choices are remembered while
    the tab is open.
  - Everything combines with search, the sort menu (new: TMDB score), Needs review / No match / Special
    editions, and Posters first.
  - Collections: a poster grid of the franchises you own (movie count and years); open one to see its
    movies in release order.
- Home: after "Recently added", a row for each of the library's biggest genres (best rated first) with
  "See all" opening the filtered library.
- Movie page: genres are links to the filtered library; age rating chip; "Part of <collection>" link.
- Your own tags (admins): "+ Tag" on a movie page, or **Select** on the Movies page to tag many movies at once
  (Select all shown / Add tag / Remove tag). Filter by tag from the category bar. Tags vanish when no movie
  uses them.
- Database schema 4 (new tables movie_genres, collections, tags, item_tags; four new metadata columns).
  Updating keeps all data; rolling back to 1.3.x with `update.sh --rollback` restores the old database.
- Unchanged: artwork saving stays off, share writing stays off, matching rules are the same.

## 1.3.1 -- 2026-11-23
- Redesigned the "Artwork in movie folders" dialog (Settings -> Libraries -> Artwork): a short intro and three
  clear steps -- 1 Share access (switch + Read-only / Writable badge, the fine print under "Details"),
  2 What to save (aligned switches with a one-line hint each: poster, fanart, .nfo, how files are named,
  save automatically for new matches, overwrite existing), 3 Run (Preview is secondary; "Write artwork" is
  the only primary button and stays disabled until the share is writable and your settings are saved;
  preview results show inline with paths relative to the library). Wider (680px), 14px+ text, better
  contrast, scrolls inside on small screens, works on phones.
- Libraries table: action buttons wrap neatly in two rows instead of running off the edge; long share paths
  wrap; the table scrolls sideways on narrow screens.
- No behaviour changes: same defaults (artwork saving and share writing stay off), same files written.

## 1.3 -- 2026-11-23
- Better automatic TMDB matching for movies:
  - Edition words in file names (Director's Cut / DIRECTORS CUT / DC, Unrated, Extended, "EXTENDED and UNRATED",
    Remastered, Theatrical, IMAX, Final Cut, Special Edition, {edition-...}) are no longer searched for; they
    show as a small edition label on the card and the movie page (filter: "Special editions").
  - Results from the file's year win; an exact title that is more than a year off is never applied
    automatically -- it is offered as a suggestion under "Needs review".
  - Retries with shorter titles: without "The Movie", without "Episode IV -", each side of a dash or colon,
    the series name for sequels ("Die Hard 3", "Iron Man Three" -> picked by year), and spelling slips
    ("Dinosour", "The Matrx") when the year agrees. When several films share a title, the better-known one
    wins near-ties.
  - Library sorting and search use the TMDB title once a movie is matched.
  - Your Fix match choices are never changed by automatic matching or "Refresh metadata".
- "Needs review" filter in movie libraries (with counts), plus "No TMDB match" and "Special editions".
  Unsure matches get a "?" badge; the movie page says why and offers **Accept** (switch to the suggested
  film) or **Looks right** (keep it).
- Save artwork into the movie folders (off by default, per library: Settings -> Libraries -> **Artwork**):
  poster.jpg, optional fanart.jpg and a Kodi / Jellyfin / Plex-compatible movie.nfo. Movies that share a
  folder with other movies (or sit in the library root) get `<file name>-poster.jpg` / `-fanart.jpg` /
  `<file name>.nfo` instead. Existing artwork / .nfo files are never replaced unless you tick Overwrite (and
  then only our own file names, rewritten in place so owner and permissions stay). **Preview (dry run)**
  lists every file first; **Write artwork for all matched items now** runs in the background with progress
  in the top pill and Settings -> Scan activity; new matches are written automatically while the option is on.
- Shares: per-share **Allow writing (artwork only)** switch that remounts the share read-write (shares stay
  read-only by default). A read-only share or a NAS that refuses writes stops the run with a clear message
  instead of failing file by file.
- Database schema 3 (applied automatically on update; existing titles with edition words are split and
  re-matched once, manual matches are kept).

## 1.2.1 -- 2026-11-23
- Fix: TMDB matching that was interrupted (e.g. by the update restart right after saving the key) or never
  started now resumes by itself -- at startup and every 5 minutes, whenever titles are still waiting for a
  lookup. Before, it only restarted after the next scan, so posters stopped filling in and the "Fetching
  posters" pill never appeared.
- Posters first: library grids default to titles with real artwork (TMDB poster or local poster.jpg) first,
  then the rest under "Without a poster yet"; as TMDB finds posters, titles move up live without losing your
  scroll position. Sort menu: Posters first / Title (A-Z) / Recently added / Year (also for TV); the choice is
  remembered per library. Home's "Recently added" shows titles with posters first.
- Faster matching: 4 lookups in flight (`MS_TMDB_WORKERS`), still within the 20 req/s limit; the pill shows
  time left.
- Settings -> Metadata: "N not looked up yet" per library and a "Match missing" button (looks up only what
  is missing; "Refresh metadata" still re-downloads everything).
- index.html stamps every JS/CSS URL with the running version automatically, so browsers always load the new
  code after an update.

## 1.2 -- 2026-11-23
- Scan progress you can see: a live pill at the top of every page ("Scanning Movies -- 312 / 2,021 · ETA ·
  current file"), a "Discovering files... N found" phase, "Fetching posters" for TMDB, and a pop-up when a
  scan finishes (added / updated / removed / errors).
- Settings -> Scan activity: per-library phase, counts, speed, ETA, files in progress, last error, recent
  log lines, and a Cancel scan button (keeps what was found; the next scan resumes).
- Movies show up while the scan runs: items are saved in small batches, the library grid and Home update
  every few seconds without losing your scroll position, posters fill in as TMDB matches (matching now
  also runs during the scan, not only at the end).
- Faster scans of big SMB libraries: folder walk and processing run at the same time, a bounded worker pool
  (MS_SCAN_WORKERS), thumbnails from a single keyframe (~10x less CPU on 4K/HEVC), unreadable files are not
  re-probed on every scan, and nothing is removed if some folders couldn't be read.
- Libraries with more than 1,000 items now list everything (was capped at 1,000); posters load lazily.
- "Recently added" uses the time each file was added, not the scan start.

## 1.1 -- 2026-11-23
- TMDB metadata for movies and TV shows: posters, backdrops, description, tagline, genres, rating,
  episode titles and stills. Key (v3 API key or v4 read token) in Settings -> Metadata or `MS_TMDB_KEY`
  in .env. Automatic matching after each scan, "Fix match" on movie/show pages (search, pick, use file
  name, automatic), Refresh metadata per library, throttled requests with 429 handling, everything
  cached locally, works without a key exactly like 1.0. TMDB attribution in the UI.
- Remux: MKV/MP4/MOV with H.264 video and audio the browser can't play (AC3, DTS, TrueHD, multichannel)
  or another audio track -> the video is copied into HLS and only the audio is converted. Seeking works;
  falls back to transcoding automatically.
- Automatic library scans: Off / Hourly / Every 6 hours / Daily, with the next scan time in Settings.
- File-name parsing: titles containing words like "Web", "Remux", "Proper" (e.g. "Charlotte's Web") are no
  longer cut short; "1917.2019.mkv" and "Blade Runner 2049 (2017)" get the right title and year.
  Already-scanned files keep their old title until a Full rescan (TMDB matching corrects most of them anyway).
- README: Caddy and nginx HTTPS reverse-proxy examples.
- Database schema 2 (migrated automatically by update.sh; existing data kept).

## 1.0 -- 2026-11-23
First release.
- Libraries: Movies, TV shows, Music, Other videos from a local folder or an SMB / NFS share mounted
  from the UI (read-only systemd mount units, root-only credentials file, sudo-restricted helper).
- Scanner: filename parsing (title/year, SxxEyy / 1x01 / season folders, track numbers), ffprobe
  (duration, codecs, resolution, audio/subtitle tracks, tags), ffmpeg thumbnails, local poster/cover
  images, embedded album art, external subtitles, incremental rescans, scheduled rescans, safe against
  an offline share (items are kept).
- Web UI: home (continue watching, recently added), poster grids, shows -> seasons -> episodes,
  albums -> tracks, search, item details, settings (libraries, shares, users, account, system).
- Playback: direct play with HTTP range/seeking; HLS transcode fallback (1080p/720p/480p/360p) with
  seek-anywhere; audio-track and subtitle selection; music player with queue; resume + watched state.
- Users: admin created at install with a random password (forced change at first sign-in),
  extra admin/viewer users, reset-admin.sh.
- install.sh / update.sh (backup, mirror, migrate, health check, auto-restore, --rollback) / status.sh.
