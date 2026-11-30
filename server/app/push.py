"""2.7.6: admin alerts for the Movinite Settings phone app, self-hosted (no Google account needed).

    events  -> data/push-events.jsonl: one JSON object per line with a rising integer `id` (the cursor). The last
               MAX_EVENTS are kept. The phone asks "what happened since cursor N" (poll) or holds a connection open (SSE).
    devices -> data/push-devices.json: who registered, for which kinds, over which transport.

Transports are pluggable: "poll" and "sse" work today (the phone pulls). "fcm" and "unifiedpush" are accepted and
stored (token / endpoint) and handled by TRANSPORTS[...]: a sender function added later gets every new event and
the registered devices of its kind, without any change to the producers (emit) or to the API.

Everything here is for admins only. No schema change.
"""
import json
import logging
import os
import shutil
import threading
import time

from . import config, db, settings

log = logging.getLogger("media-server.push")

KINDS = {
    "peer_down": "A shared server cannot be reached, or stopped sharing",
    "transcode_failed": "A video could not be converted for a viewer",
    "playback_problem": "A viewer reported skipping or stalling",
    "share_request": "Another server joined a share, or an invite for one was used",
    "user_signup": "A new person joined from an invite",
    "disk_low": "Free space on the data disk is low",
    "update_available": "A newer Movinite is available",
    "server_started": "This server (re)started",
}
SEVERITY = {"peer_down": "warn", "transcode_failed": "warn", "playback_problem": "info", "share_request": "info",
            "user_signup": "info", "disk_low": "critical", "update_available": "info", "server_started": "info"}
TRANSPORTS = {"poll": None, "sse": None, "fcm": None, "unifiedpush": None}   # name -> sender(event, device) once added
MAX_EVENTS = 1000
MAX_DEVICES = 50
MAX_SSE = 8
SSE_MAX_AGE_S = 600
SSE_PING_S = 15
DEDUPE_S = {"peer_down": 1800, "transcode_failed": 600, "playback_problem": 600, "disk_low": 6 * 3600,
            "update_available": 7 * 86400, "server_started": 0, "share_request": 0, "user_signup": 0}

_lock = threading.Condition()
_events = []             # newest last
_next_id = [0]
_loaded = [False]
_dedupe = {}             # (kind, key) -> time
_sse_open = [0]
_fails = {}               # peer_id -> consecutive unreachable checks
_dlock = threading.Lock()


def _efile():
    return config.DATA_DIR / "push-events.jsonl"


def _dfile():
    return config.DATA_DIR / "push-devices.json"


def _load():
    if _loaded[0]:
        return
    with _lock:
        if _loaded[0]:
            return
        _events.clear()
        try:
            for line in _efile().read_text(encoding="utf-8").splitlines()[-MAX_EVENTS:]:
                try:
                    e = json.loads(line)
                    if isinstance(e, dict) and isinstance(e.get("id"), int):
                        _events.append(e)
                except ValueError:
                    continue
        except OSError:
            pass
        _next_id[0] = max([e["id"] for e in _events] or [0])
        _loaded[0] = True


def _clip(v, n):
    return str(v if v is not None else "")[:n]


def emit(kind, title, body="", data=None, key=""):
    """Record one admin alert. `key` de-duplicates a repeating condition (the same peer down again within DEDUPE_S[kind]
    is not a new alert). Never raises. Returns the event, or None when it was a repeat."""
    try:
        if kind not in KINDS:
            return None
        _load()
        now = time.time()
        gap = DEDUPE_S.get(kind, 0)
        with _lock:
            if gap and key is not None:
                k = (kind, str(key))
                if now - _dedupe.get(k, 0) < gap:
                    return None
                _dedupe[k] = now
                if len(_dedupe) > 2000:
                    _dedupe.clear()
            _next_id[0] += 1
            ev = {"id": _next_id[0], "ts": int(now), "kind": kind, "severity": SEVERITY.get(kind, "info"),
                  "title": _clip(title, 120), "body": _clip(body, 300), "data": _clean_data(data)}
            _events.append(ev)
            if len(_events) > MAX_EVENTS:
                del _events[:len(_events) - MAX_EVENTS]
            try:
                with open(_efile(), "a", encoding="utf-8") as f:
                    f.write(json.dumps(ev, separators=(",", ":")) + "\n")
                if ev["id"] % 200 == 0:
                    _efile().write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in _events), encoding="utf-8")
            except OSError:
                log.debug("push event file", exc_info=True)
            _lock.notify_all()
        _fan_out(ev)
        return ev
    except Exception:
        log.debug("push emit", exc_info=True)
        return None


def _clean_data(d):
    """Small flat facts the app can link on (ids, names, numbers). Never paths, tokens or addresses."""
    out = {}
    if isinstance(d, dict):
        for k, v in list(d.items())[:12]:
            if isinstance(v, (int, float, bool)) or v is None:
                out[str(k)[:24]] = v
            elif isinstance(v, str):
                out[str(k)[:24]] = v[:120]
    return out


def _fan_out(ev):
    """Hand the event to every registered device whose transport has a sender (none yet: poll and SSE are pull)."""
    try:
        for dev in list_devices(None):
            send = TRANSPORTS.get(dev.get("transport") or "poll")
            if send and (not dev.get("kinds") or ev["kind"] in dev["kinds"]):
                try:
                    send(ev, dev)
                except Exception:
                    log.debug("push sender", exc_info=True)
    except Exception:
        pass


def latest_cursor():
    _load()
    with _lock:
        return _next_id[0]


def since(cursor=0, limit=100, kinds=None):
    """(events with id > cursor, oldest first, newest cursor). `kinds` filters (the cursor still advances past the rest)."""
    _load()
    limit = max(1, min(int(limit or 100), 500))
    with _lock:
        newest = _next_id[0]
        rows = [e for e in _events if e["id"] > int(cursor or 0)]
    if kinds:
        rows = [e for e in rows if e["kind"] in kinds]
    more = len(rows) > limit
    rows = rows[:limit]
    return rows, (rows[-1]["id"] if (more and rows) else newest), more


def wait_for(cursor, timeout):
    """Block until an event newer than `cursor` exists (or the timeout passes)."""
    _load()
    with _lock:
        if _next_id[0] > int(cursor or 0):
            return True
        return _lock.wait(timeout) and _next_id[0] > int(cursor or 0)


# ---------------------------------------------------------------- devices
def _read_devices():
    try:
        d = json.loads(_dfile().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_devices(d):
    tmp = _dfile().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(_dfile())


def _valid_id(v):
    v = str(v or "")
    return v if (8 <= len(v) <= 64 and all(ch.isalnum() or ch in "-_" for ch in v)) else ""


def register(user, sid, device_id, kinds=None, transport="poll", endpoint=None, name=None):
    """Register (or update) a phone for alerts. Raises ValueError with a plain message for bad input."""
    did = _valid_id(device_id)
    if not did:
        raise ValueError("device_id must be 8 to 64 letters, digits, - or _")
    ks = []
    for k in (kinds or []):
        if k not in KINDS:
            raise ValueError("Unknown alert kind: %s" % _clip(k, 40))
        if k not in ks:
            ks.append(k)
    tr = transport if transport in TRANSPORTS else "poll"
    ep = None
    if endpoint and tr in ("fcm", "unifiedpush"):
        ep = str(endpoint)[:600]
        if tr == "unifiedpush" and not ep.startswith("https://"):
            raise ValueError("A UnifiedPush endpoint must be an https:// address")
    with _dlock:
        d = _read_devices()
        # drop registrations whose sign-in no longer exists
        live = {r["token"][:16] for r in db.rows("SELECT token FROM sessions WHERE expires_at>?", (int(time.time()),))}
        for k in [k for k, v in d.items() if v.get("sid") not in live]:
            d.pop(k, None)
        if did not in d and len(d) >= MAX_DEVICES:
            raise ValueError("Too many registered devices; remove one first")
        old = d.get(did) or {}
        d[did] = {"user_id": user["id"], "sid": sid, "kinds": ks, "transport": tr, "endpoint": ep,
                  "name": _clip(name or old.get("name") or "", 60), "created": old.get("created") or int(time.time()),
                  "updated": int(time.time())}
        _write_devices(d)
        return dict(d[did], device_id=did, kinds=ks or sorted(KINDS))


def unregister(user, device_id):
    did = _valid_id(device_id)
    with _dlock:
        d = _read_devices()
        v = d.get(did)
        if not v or int(v.get("user_id") or 0) != int(user["id"]):
            return False
        d.pop(did, None)
        _write_devices(d)
    return True


def list_devices(user=None):
    d = _read_devices()
    out = []
    for did, v in d.items():
        if user is not None and int(v.get("user_id") or 0) != int(user["id"]):
            continue
        out.append(dict(v, device_id=did))
    return out


def device_kinds(user, device_id):
    """The kinds a registered device wants (None = all kinds, also for an unregistered caller)."""
    v = _read_devices().get(_valid_id(device_id))
    if not v or int(v.get("user_id") or 0) != int(user["id"]):
        return None
    return v.get("kinds") or None


# ---------------------------------------------------------------- SSE
def sse_stream(cursor, kinds=None):
    """Generator of Server-Sent-Events text for one phone. Ends after SSE_MAX_AGE_S (the phone reconnects with
    Last-Event-ID, so nothing is missed). Raises RuntimeError when too many are open."""
    with _lock:
        if _sse_open[0] >= MAX_SSE:
            raise RuntimeError("Too many open alert streams")
        _sse_open[0] += 1
    try:
        t0 = time.time()
        cur = int(cursor or 0)
        yield "retry: 5000\n\n"
        while time.time() - t0 < SSE_MAX_AGE_S:
            rows, newest, more = since(cur, 100, kinds)
            for e in rows:
                yield "id: %d\nevent: alert\ndata: %s\n\n" % (e["id"], json.dumps(e, separators=(",", ":")))
            if rows:
                cur = rows[-1]["id"] if more else max(cur, newest)
                continue
            cur = max(cur, newest)
            if not wait_for(cur, SSE_PING_S):
                yield ": ping %d\n\n" % int(time.time())
    finally:
        with _lock:
            _sse_open[0] = max(0, _sse_open[0] - 1)


# ---------------------------------------------------------------- producers
def from_activity(kind, user=None, actor=None, detail=None):
    """Called by useractivity.record for the few activity kinds that are admin alerts. Never raises."""
    try:
        d = detail if isinstance(detail, dict) else {}
        who = actor or (user or {}).get("username") or ""
        if kind == "invite_accepted":
            emit("user_signup", "New person joined", "%s accepted an invite" % who if who else "An invite was accepted",
                 {"user": _clip(who, 60), "role": _clip(d.get("role"), 20)}, key=None)
        elif kind == "share_pair":
            emit("share_request", "%s connected a share" % (d.get("peer") or who or "Another server"),
                 "Review what it can see in Sharing", {"peer": _clip(d.get("peer"), 60)}, key=None)
        elif kind == "share_revoked":
            emit("peer_down", "%s stopped sharing with this server" % (d.get("peer") or who or "A server"), "",
                 {"peer": _clip(d.get("peer"), 60), "state": "revoked_by_remote"}, key="rev:%s" % (d.get("peer") or who))
    except Exception:
        log.debug("push from_activity", exc_info=True)


def peer_state(peer_id, state, err=None):
    """A shared server's state changed (fed._note_remote_state / health): alert on the way down only."""
    if not state or state == "ok":
        _recovered(peer_id)
        return
    if state == "unreachable":             # one missed check is a blip; two in a row is an outage
        with _lock:
            _fails[peer_id] = _fails.get(peer_id, 0) + 1
            if _fails[peer_id] < 2:
                return
    p = db.row("SELECT name FROM peers WHERE id=?", (peer_id,)) or {}
    nice = {"unreachable": "can't be reached", "revoked_by_remote": "stopped sharing with this server",
            "identity_changed": "answered with a different identity"}.get(state, state)
    emit("peer_down", "%s %s" % (p.get("name") or "A shared server", nice), _clip(err, 200),
         {"peer_id": peer_id, "state": _clip(state, 40)}, key=peer_id)


def _recovered(peer_id):
    with _lock:
        _fails.pop(peer_id, None)
        _dedupe.pop(("peer_down", str(peer_id)), None)


def check_disk():
    """disk_low: below max(5 GB, 5%) free on the data disk. One alert until it recovers."""
    try:
        du = shutil.disk_usage(str(config.DATA_DIR))
    except OSError:
        return
    low_gb = 5.0
    try:
        low_gb = float(settings.get("disk_low_gb", "5") or 5)
    except (TypeError, ValueError):
        pass
    low = du.free < low_gb * 1e9 or du.free < du.total * 0.05
    if low:
        emit("disk_low", "Low disk space", "%.1f GB free on the data disk" % (du.free / 1e9),
             {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1)}, key="data")
    else:
        with _lock:
            _dedupe.pop(("disk_low", "data"), None)


def check_update():
    """update_available: only when Settings > System has an update feed address (a URL returning {"version": "x.y.z"}).
    There is no public release feed yet, so this stays off until one is set (settings key update_feed_url)."""
    url = (settings.get("update_feed_url", "") or "").strip()
    if not url.startswith("https://"):
        return
    from .version import __version__
    try:
        import urllib.request
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Movinite/%s" % __version__}), timeout=10) as r:
            ver = str(json.loads(r.read(20000).decode()).get("version") or "")
    except Exception:
        return

    def tup(v):
        try:
            return tuple(int(x) for x in v.split("."))
        except ValueError:
            return ()
    if tup(ver) and tup(ver) > tup(__version__):
        emit("update_available", "Movinite %s is available" % ver[:20], "This server runs %s" % __version__,
             {"version": ver[:20]}, key=ver)


def loop(stop_flag):
    """Background checks (disk, update feed). The producers elsewhere call emit() themselves."""
    time.sleep(30)
    n = 0
    while not stop_flag():
        try:
            check_disk()
            if n % 36 == 0:          # about every 6 hours
                check_update()
        except Exception:
            log.debug("push loop", exc_info=True)
        n += 1
        for _ in range(60):          # 10 minutes, in steps so shutdown is quick
            if stop_flag():
                return
            time.sleep(10)
