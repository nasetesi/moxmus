# Movinite server 2.7.6: API for the Movinite Settings app

Server 2.7.6 adds what the **Movinite Settings** admin phone app needs: signing in from the player app with no password typed
on the phone, one call for the home screen, and self-hosted alerts (no Google / Firebase account). It stays on **database
schema 16**: nothing here changes the database. Examples use `192.0.2.10`.

Everything below is **admin only**. A non-admin gets `403`; no sign-in gets `401`.

## Tokens

A token is the same kind of session the web UI uses. Send it on every call as

    Authorization: Bearer <token>

(`X-Movinite-Session: <token>` and the `ms_session` cookie also work.) `GET /api/me` tells you who it is.

* A token made by the hand-off below is named **"Movinite Settings · <phone name>"** and is listed in `GET /api/me/sessions`
  (`"kind": "settings_app"`). The admin can sign it out from the player app (Account > Devices) or
  `DELETE /api/me/sessions/{id}`; it stops working at once.
* It lasts **180 days** (`MS_DEVICE_TOKEN_DAYS`) and slides forward each time it is used. Ordinary sessions last 30 days.
* Changing your own password with "sign out other devices" (the default) also signs the Settings app out; a `401` means
  "hand off again".

## 1. Hand-off sign-in

### `POST /api/handoff/start` (player app, signed in as an admin)

    { "device_id": "<8-64 chars: letters, digits, - or _>" }      ->  200  { "code": "K7M2Q9XWBH4T", "expires_in": 120 }

* `device_id` is a random id the **Settings app** made (and shows or passes to the player app). The code only works from that id.
* One-time, valid 120 seconds, 12 characters (no 0/O/1/I), held in memory as a hash (a server restart voids unused codes).
* `400` bad device_id, `403` not an admin, `429` more than 6 codes a minute.
* Response is `Cache-Control: no-store`.

### `POST /api/handoff/redeem` (Settings app, no sign-in)

    { "code": "K7M2Q9XWBH4T", "device_id": "<same id>", "device_name": "Galaxy S24 Ultra" }

    ->  200 {
          "token": "<long-lived device token>",
          "token_days": 180,
          "user": { "id": 1, "username": "admin", "is_admin": true, "role": "admin", "email": null },
          "server_name": "Movinite", "server_version": "2.7.6"
        }

* `400` for a wrong, reused, expired or other-device code (one message on purpose: "That code is not valid. Ask the player
  app for a new one"). A try with the wrong `device_id` **uses up** the code.
* `403` if the code's user is not an admin (or has to change their password first).
* `429` after 10 failed tries from one address in 5 minutes (the same limit as password sign-in).
* The code is case-insensitive; spaces and dashes are ignored.
* The sign-in shows in Activity > Sign-ins as "Movinite Settings · <phone>", `via: handoff`.

## 2. `GET /api/settings/dashboard`

One call for the home screen (cheap; poll every 5-10 s while the screen is open). `Cache-Control: no-store`.

    {
      "generated_at": 1795965669,
      "server": {
        "name": "Movinite", "version": "2.7.6", "started_at": 1795960000, "uptime_s": 5669,   // this program
        "host_uptime_s": 1234567,                                                            // the machine
        "cpu_percent": 12.5, "cpus": 8, "load": [0.4, 0.3, 0.2],
        "mem": { "total": 33554432000, "used": 9000000000, "available": 24554432000 },       // bytes
        "disks": [ { "name": "Data", "total": 0, "used": 0, "free": 0 }, ... ],              // bytes; Data + mounted shares
        "data_disk_free_gb": 212.4, "data_disk_total_gb": 465.7,
        "transcode": { "streams": 2, "hw_streams": 2, "hw_mode": "auto", "hw_method": "vaapi",
                       "hw_label": "Intel Arc (VAAPI)", "hw_name": "Arc A310" },
        "background": { "running": 0, "kind": null, "ffmpeg": 0 }                            // cache / preload jobs
      },
      "now_playing": [ { "user_id": 2, "username": "bob", "item": { "id": 7, "title": "...", "poster": "..." },
                         "player": "web", "mode": "transcode", "profile": "1080p", "started": 1795965000, "idle_s": 3,
                         "position": 120.5, "progress": 0.02, "transcode": { "encoder": "vaapi", "stage": "..." } | null,
                         "device": "...", "ip": "..." } ],            // same objects as GET /api/admin/activity/now
      "libraries": { "count": 4, "items": 5321, "scanning": 0,
                     "list": [ { "id": 1, "name": "Movies", "kind": "movies", "items": 1200, "scan": "idle" | "queued" | "scanning" } ] },
      "recent_activity": [ { "id": 99, "ts": 1795965600, "kind": "login", "who": "bob", "title": null, "device": "Chrome on Windows" } ],   // newest 15
      "pending": { "invites": 1, "share_codes": 1,
                   "invite_list":     [ { "id": 3, "email": "...", "role": "view", "created_at": 0, "expires_at": 0, "sent": true } ],   // newest 5
                   "share_code_list": [ { "id": 2, "label": null, "created_at": 0, "expires_at": 0 } ] },
      "peers": [ { "id": 1, "name": "Harbor", "direction": "both", "status": "active", "state": "ok" | "unreachable" | "revoked_by_remote" | "identity_changed",
                   "ok": true, "last_seen": 1795965600, "last_error": null, "live_streams": 0,
                   "libraries_they_share": 3, "libraries_i_share": 2 } ],           // no addresses
      "problems": { "playback_reports_24h": 2, "latest": [ { "ts": 0, "user": "bob", "title": "...", "stalls": 6, "stall_s": 14.0 } ] },
      "push": { "cursor": 41, "kinds": { "<kind>": "<description>" }, "devices": 1 },
      "handoff": { "open_codes": 0 }
    }

"Pending share requests": a Movinite share starts from a code this server made (`share_codes`, waiting to be used), so
`pending.share_codes` is the list of waiting share codes; a server that connects shows up as a `share_request` alert.

## 3. Alerts (self-hosted push)

Events are stored on the server (`data/push-events.jsonl`, newest 1000, a rising integer `id` is the cursor). The phone
asks for what is newer than its cursor (poll) or keeps a connection open (SSE). Devices that registered are kept in
`data/push-devices.json` (0600). A device whose token was signed out is dropped.

### Event

    { "id": 41, "ts": 1795965669, "kind": "peer_down", "severity": "warn" | "info" | "critical",
      "title": "Harbor can't be reached", "body": "...", "data": { ... } }

| kind | severity | when | `data` | repeats |
|---|---|---|---|---|
| `peer_down` | warn | a shared server missed two checks in a row, answered with a different identity, or stopped sharing with this server | `peer_id` or `peer`, `state` | once per 30 min per server (and again after it recovers) |
| `transcode_failed` | warn | a video could not be converted and no fallback was left | `item`, `method`, `stage` | once per 10 min per title |
| `playback_problem` | info | a viewer's player reported 3+ stalls, 10+ s waiting, or a fatal error | `item`, `user`, `stalls`, `mode` | once per 10 min per viewer + title |
| `share_request` | info | another server connected a share to this one | `peer` | every time |
| `user_signup` | info | an invite was accepted and the account created | `user`, `role` | every time |
| `disk_low` | critical | the data disk has under 5 GB (setting `disk_low_gb`) or 5 % free | `free_gb`, `total_gb` | once per 6 h until space returns |
| `update_available` | info | only when `update_feed_url` is set (https URL returning `{"version":"x.y.z"}`); there is no public feed yet, so off by default | `version` | once per version |
| `server_started` | info | the server (re)started | | every start |

`data` only carries short ids, names and numbers; never a path, address or token.

### `POST /api/push/register`

    { "device_id": "<same id as the hand-off>", "kinds": ["peer_down", "disk_low"],      // [] or omitted = all kinds
      "transport": "poll" | "sse" | "fcm" | "unifiedpush",                                // default "poll"
      "endpoint": "<fcm token or https UnifiedPush endpoint, only for those two>", "name": "S24" }
    ->  200  { "device_id": "...", "kinds": [...], "transport": "poll", "user_id": 1, ... }

`400` for a bad `device_id`, an unknown kind or a non-https UnifiedPush endpoint. At most 50 devices.
`DELETE /api/push/register?device_id=...` (or a JSON body `{"device_id": ...}`) unregisters: `200`, or `404` if it was not registered.
`GET /api/push/devices` lists this admin's registrations and the available kinds.

### `GET /api/push/events?since=<cursor>[&limit=100][&kinds=a,b][&device_id=...]` (poll)

    ->  { "events": [ <event>, ... oldest first ], "cursor": 41, "more": false }

* Save `cursor` and send it back as `since`. `more: true` means ask again at once (the cursor then stops at the last event returned).
* **No `since`** returns no events and the newest cursor: a fresh install starts from "now".
* With `device_id` the device's registered kinds filter the list (or give `kinds=` yourself). The cursor still moves past events you filtered out.
* Suggested polling: every 30-60 s in the background (WorkManager), faster while the app is open.

### `GET /api/push/stream[?since=<cursor>][&device_id=...]` (SSE)

`text/event-stream`. Missed events since the cursor (or `Last-Event-ID`) are sent first, then each new one:

    id: 41
    event: alert
    data: {"id":41,"ts":...,"kind":"peer_down",...}

A comment line `: ping <time>` arrives every 15 s. The server ends the stream after 10 minutes (reconnect with `Last-Event-ID`),
allows 8 streams at once (`429` beyond that), and without `since` or `Last-Event-ID` starts from now.

### Later: FCM or UnifiedPush

`fcm` and `unifiedpush` registrations are already accepted and stored (token or endpoint). Nothing sends to them yet:
`app/push.py` has `TRANSPORTS = {"fcm": None, "unifiedpush": None, ...}`, a sender function put there is called with
every new event and the registered device, with no change to the API or the places that raise alerts.

## 4. Other changes that matter to the app

* **Guard fix.** Before 2.7.6 the per-library rule for restricted users (and the Now Playing feed) only looked at the cookie, so
  a Bearer / `X-Movinite-Session` client skipped it. It now applies to every token source. (Admin tokens are unaffected.)
* **Bearer parity** is tested: all 44 parameter-less `GET /api/*` routes answer a Bearer token, an `X-Movinite-Session`
  header and the cookie with the same status. Every endpoint the design lists exists, except two placeholders that the
  above replaces: `/api/admin/dashboard` -> `GET /api/settings/dashboard`, `/api/devices/{id}/push-token` -> `POST /api/push/register`.

## 5. Gaps (what does not work from the phone yet)

1. **Connect Gmail (OAuth).** `POST /api/gmail/connect` works with a token, but Google redirects the phone's **browser** back to
   `GET /api/gmail/callback`, which needs a cookie session (the sign-in state is deliberately tied to the session that started it).
   From the app use the paste route: `POST /api/gmail/connect {"paste": true}`, then `POST /api/gmail/paste {"url": ...}`
   (both accept the token), or send the admin to the web UI. Left as it is for safety.
2. **Poster Sounds** are stored only in the browser (`localStorage`, key `ms-sound:<user>`), so the app cannot read or set
   them. It would need a per-account server setting (`/api/me/prefs` today only holds the skip-intro / skip-credits flags).
3. **Player quality cap** is also player-local (the player decides), nothing for the app to change on the server.
4. **FCM / UnifiedPush** are not sending yet (see above). Without them the phone only hears about alerts when it polls or
   holds a stream open (Android can stop a background app from doing that; a UnifiedPush distributor is the fix).
5. **Update alerts** need an update feed address; no public release feed exists yet, so `update_available` stays quiet.
6. **Alerts go to every admin's devices**; there is no per-event mute besides the `kinds` list a phone registers.
7. A hand-off code lives in memory: restarting the server (an update) voids unused codes. A signed-in device token survives.
8. `GET /api/settings/dashboard` shows peers by name and state only; to see addresses, fingerprints or grants use `GET /api/sharing`.
