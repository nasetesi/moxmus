"""1.6: is each network-share library still reachable?  Shown as a dot next to the library in the side menu.

Cheap and cached: a background loop checks every share library every CHECK_EVERY_S seconds (and on demand,
at most once per MIN_GAP_S).  A check never blocks the server: the share's mount is looked up in /proc/self/mounts,
then the library folder is listed in a separate daemon thread that gets LIST_TIMEOUT_S seconds -- a hung CIFS/NFS
mount just leaves that thread waiting (and no second one is started for the same library until it returns).

States: online (green), slow (amber: answered, but took > SLOW_MS), stuck (amber: no answer within the timeout),
offline (red: not mounted, folder missing or an error), checking (grey: not checked yet).
Nothing here remounts a share or changes its settings (the existing share watchdog is unchanged).
Local-folder libraries are not checked (no dot).
"""
import logging
import os
import threading
import time

from . import db, shares

log = logging.getLogger("media-server.sharehealth")
CHECK_EVERY_S = 45
LIST_TIMEOUT_S = 3.0
SLOW_MS = 1500
MIN_GAP_S = 5

_lock = threading.Lock()
_state = {}        # lib_id -> {"state", "reason", "checked_at", "ms"}
_probes = {}       # lib_id -> Thread still listing (a hung mount)
_last_all = 0.0


def _list_dir(path, box):
    try:
        with os.scandir(path) as it:
            for _ in it:
                break
        box["ok"] = True
    except FileNotFoundError:
        box["err"] = "folder not found on the share"
    except PermissionError:
        box["err"] = "no permission to read the folder"
    except OSError as e:
        box["err"] = e.strerror or str(e)


def check(lib):
    """Check one library row (dict with id, path, share_id).  Returns and caches its state."""
    lid = lib["id"]
    now = time.time()
    if not lib.get("share_id"):
        return None
    if not shares.is_mounted(lib["share_id"]):
        st = {"state": "offline", "reason": "share not mounted", "ms": None}
    else:
        with _lock:
            prev = _probes.get(lid)
        if prev is not None and prev.is_alive():
            st = {"state": "stuck", "reason": "the share is not answering (an earlier check is still waiting)", "ms": None}
        else:
            box = {}
            t = threading.Thread(target=_list_dir, args=(lib["path"], box), daemon=True, name="share-probe-%d" % lid)
            t0 = time.monotonic()
            t.start()
            t.join(LIST_TIMEOUT_S)
            ms = int((time.monotonic() - t0) * 1000)
            if t.is_alive():
                with _lock:
                    _probes[lid] = t
                st = {"state": "stuck", "reason": "the share did not answer within %g s" % LIST_TIMEOUT_S, "ms": None}
            elif box.get("ok"):
                with _lock:
                    _probes.pop(lid, None)
                st = {"state": "slow" if ms > SLOW_MS else "online", "reason": ("slow to answer (%d ms)" % ms) if ms > SLOW_MS else "", "ms": ms}
            else:
                with _lock:
                    _probes.pop(lid, None)
                st = {"state": "offline", "reason": box.get("err") or "unreachable", "ms": ms}
    st["checked_at"] = now
    with _lock:
        old = _state.get(lid)
        _state[lid] = st
    if old and old["state"] != st["state"]:
        log.info("library %d share: %s -> %s %s", lid, old["state"], st["state"], st["reason"])
    return st


def check_all(force=False):
    """Check every share library, in parallel.  Rate-limited unless force."""
    global _last_all
    with _lock:
        if not force and time.time() - _last_all < MIN_GAP_S:
            return False
        _last_all = time.time()
    libs = [dict(r) for r in db.rows("SELECT id, path, share_id FROM libraries WHERE share_id IS NOT NULL")]
    ts = [threading.Thread(target=check, args=(l,), daemon=True) for l in libs]
    for t in ts:
        t.start()
    for t in ts:
        t.join(LIST_TIMEOUT_S + 2)
    with _lock:
        for lid in [k for k in _state if k not in {l["id"] for l in libs}]:
            _state.pop(lid, None)
    return True


def get(lib):
    """What the API shows for a library: None for local folders; age_s = seconds since the check."""
    if not lib.get("share_id"):
        return None
    with _lock:
        st = dict(_state.get(lib["id"]) or {"state": "checking", "reason": "", "ms": None, "checked_at": None})
    st["age_s"] = int(time.time() - st["checked_at"]) if st.get("checked_at") else None
    st.pop("checked_at", None)
    sp = speed(lib["share_id"])
    st["mbps"] = sp["mbps"] if sp else None        # 2.9.3: measured read speed of the share, MB/s
    return st


# ---------------------------------------------------------------------------------------------------------
# 2.9.3: how fast is each share?  A title that is on two shares is shown and played from the faster one
# (titles.lib_rank).  Every SPEED_EVERY_S, and only while nobody is streaming, SPEED_MB megabytes are read from
# the middle of one large file on the share and timed.  The figure is smoothed and kept in the settings table,
# so the choice survives a restart and does not flip on one odd reading.
# ---------------------------------------------------------------------------------------------------------
SPEED_EVERY_S = 1800
SPEED_MB = 16
SPEED_TIMEOUT_S = 20.0
SPEED_MIN_FILE = 512 * 1024 * 1024
SPEED_KEY = "share_speed"
FAST_MBPS = 100.0          # at least this: tier 0, as good as a local disk
SLOW_MBPS = 20.0           # below this: tier 2
_speed = None              # share_id -> {"mbps", "at"}
_speed_probe = {}          # share_id -> Thread still reading


def _speed_load():
    global _speed
    if _speed is None:
        try:
            import json
            from . import settings
            raw = json.loads(settings.get(SPEED_KEY) or "{}")
            _speed = {int(k): {"mbps": float(v["mbps"]), "at": float(v.get("at") or 0)} for k, v in raw.items()}
        except Exception:
            _speed = {}
    return _speed


def _speed_save():
    try:
        import json
        from . import settings
        settings.put(SPEED_KEY, json.dumps({str(k): v for k, v in (_speed or {}).items()}))
    except Exception:
        log.exception("share speed save")


def speed(share_id):
    """{"mbps", "at"} for a share, or None when it has not been measured."""
    if not share_id:
        return None
    with _lock:
        v = _speed_load().get(int(share_id))
        return dict(v) if v else None


def tier(share_id, state=None):
    """0 = fast (or a local folder), 1 = medium or not measured yet, 2 = slow.  A share that is answering
    slowly right now is one tier worse."""
    if not share_id:
        return 0
    sp = speed(share_id)
    t = 1 if not sp else (0 if sp["mbps"] >= FAST_MBPS else 1 if sp["mbps"] >= SLOW_MBPS else 2)
    return t + (1 if state == "slow" else 0)


def note_speed(share_id, mbps, now=None):
    """Record one measurement (smoothed with the last one)."""
    now = time.time() if now is None else now
    mbps = max(0.1, float(mbps))
    with _lock:
        cur = _speed_load().get(int(share_id))
        val = mbps if not cur else round(0.5 * cur["mbps"] + 0.5 * mbps, 1)
        _speed[int(share_id)] = {"mbps": round(val, 1), "at": now}
        _speed_save()
    return val


def _read_speed(path, box):
    try:
        size = os.path.getsize(path)
        want = SPEED_MB * 1024 * 1024
        import random
        off = random.randrange(0, max(1, (size - want) // (1024 * 1024))) * 1024 * 1024 if size > want else 0
        fd = os.open(path, os.O_RDONLY)
        try:
            try:
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)      # read from the share, not from memory
            except (AttributeError, OSError):
                pass
            os.lseek(fd, off, os.SEEK_SET)
            t0 = time.monotonic()
            got = 0
            while got < want:
                b = os.read(fd, min(1024 * 1024, want - got))
                if not b:
                    break
                got += len(b)
            dt = max(1e-4, time.monotonic() - t0)
        finally:
            os.close(fd)
        if got >= 1024 * 1024:
            box["mbps"] = got / 1024 / 1024 / dt
    except OSError as e:
        box["err"] = e.strerror or str(e)


def probe_speeds(force=False, busy=None, now=None):
    """Measure the shares that are due.  Skipped while someone is streaming.  Returns {share_id: MB/s} measured now."""
    now = time.time() if now is None else now
    if busy is None:
        try:
            from . import preload
            busy = preload.busy()
        except Exception:
            busy = False
    if busy and not force:
        return {}
    out = {}
    for sh in db.rows("SELECT DISTINCT share_id FROM libraries WHERE share_id IS NOT NULL"):
        sid = sh["share_id"]
        cur = speed(sid)
        if not force and cur and now - cur["at"] < SPEED_EVERY_S:
            continue
        libs = [dict(r) for r in db.rows("SELECT id, path, share_id FROM libraries WHERE share_id=?", (sid,))]
        with _lock:
            states = [(_state.get(l["id"]) or {}).get("state") for l in libs]
            prev = _speed_probe.get(sid)
        if prev is not None and prev.is_alive():
            continue                                  # an earlier read is still waiting on the share
        if not any(s in ("online", "slow") for s in states):
            continue
        f = db.row("SELECT path FROM items WHERE library_id IN (%s) AND media_type='video' AND size>=? ORDER BY RANDOM() LIMIT 1"
                   % ",".join("?" * len(libs)), [l["id"] for l in libs] + [SPEED_MIN_FILE])
        if not f:
            continue
        box = {}
        t = threading.Thread(target=_read_speed, args=(f["path"], box), daemon=True, name="share-speed-%d" % sid)
        t.start()
        t.join(SPEED_TIMEOUT_S)
        if t.is_alive():
            with _lock:
                _speed_probe[sid] = t
            v = note_speed(sid, SPEED_MB / SPEED_TIMEOUT_S, now)       # slower than this, whatever it is
            log.info("share %d speed: no %d MB in %g s -> %.1f MB/s", sid, SPEED_MB, SPEED_TIMEOUT_S, v)
        elif box.get("mbps"):
            with _lock:
                _speed_probe.pop(sid, None)
            v = note_speed(sid, box["mbps"], now)
            log.info("share %d speed: %.0f MB/s now, %.0f MB/s smoothed", sid, box["mbps"], v)
        else:
            continue
        out[sid] = v
    return out


def loop(stop):
    time.sleep(3)
    while not stop():
        try:
            check_all(force=True)
        except Exception:
            log.exception("share health check")
        try:
            probe_speeds()
        except Exception:
            log.exception("share speed check")
        for _ in range(CHECK_EVERY_S):
            if stop():
                return
            time.sleep(1)
