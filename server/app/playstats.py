"""2.7.4: light playback stall reports from the web / phone player, visible to admins (Settings > System).

The in-page player sends one small report when something went wrong during a play (stalls, dropped frames, failed or
slow segments) and when the play ends. Stored: the title, the quality, the numbers and the device class. Never stored:
tickets, addresses, cookies, file paths. Kept in memory and in data/playback-reports.jsonl (last MAX_KEEP reports) so a
restart does not lose them; no database change.
"""
import json
import logging
import threading
import time
from collections import deque

from . import config

log = logging.getLogger("media-server")

MAX_KEEP = 300
MIN_GAP_S = 8            # one report per person every 8 seconds ...
MAX_PER_HOUR = 90        # ... and at most this many an hour
_lock = threading.Lock()
_recent = deque(maxlen=MAX_KEEP)
_last = {}               # user id -> [last ts, [timestamps within the hour]]
_loaded = [False]


def _path():
    return config.DATA_DIR / "playback-reports.jsonl"


def _load():
    if _loaded[0]:
        return
    _loaded[0] = True
    try:
        for line in _path().read_text(encoding="utf-8").splitlines()[-MAX_KEEP:]:
            try:
                _recent.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass


def _s(v, n=80):
    return str(v if v is not None else "")[:n]


def _num(v, lo=0, hi=10 ** 9, nd=0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    f = max(lo, min(hi, f))
    return round(f, nd) if nd else int(f)


def clean(body: dict) -> dict:
    """Keep only known, bounded fields."""
    b = body if isinstance(body, dict) else {}
    errs = []
    for e in (b.get("errors") or [])[:8]:
        if isinstance(e, dict):
            errs.append({"details": _s(e.get("details"), 40), "n": _num(e.get("n"), 0, 10000), "fatal": bool(e.get("fatal"))})
    return {
        "item": _num(b.get("item"), -10 ** 9, 10 ** 9), "title": _s(b.get("title"), 120), "mode": _s(b.get("mode"), 24),
        "shared": bool(b.get("shared")), "peer": _s(b.get("peer"), 40), "reason": _s(b.get("reason"), 16),
        "device": {"kind": _s((b.get("device") or {}).get("kind"), 16), "webview": bool((b.get("device") or {}).get("webview")),
                   "ua": _s((b.get("device") or {}).get("ua"), 90), "disp": _num((b.get("device") or {}).get("disp"), 0, 20000),
                   "dec": _num((b.get("device") or {}).get("dec"), 0, 20000), "hevc": bool((b.get("device") or {}).get("hevc"))},
        "play_s": _num(b.get("play_s"), 0, 10 ** 6, 1), "stalls": _num(b.get("stalls"), 0, 100000), "stall_s": _num(b.get("stall_s"), 0, 10 ** 6, 1),
        "frags": _num(b.get("frags"), 0, 10 ** 6), "frag_ms_avg": _num(b.get("frag_ms_avg"), 0, 10 ** 6), "frag_ms_max": _num(b.get("frag_ms_max"), 0, 10 ** 6),
        "frag_kbps_avg": _num(b.get("frag_kbps_avg"), 0, 10 ** 7), "dropped": _num(b.get("dropped"), 0, 10 ** 8), "frames": _num(b.get("frames"), 0, 10 ** 8),
        "buffer_s": _num(b.get("buffer_s"), 0, 10 ** 5, 1), "errors": errs,
    }


def record(user: dict, body: dict) -> bool:
    now = time.time()
    uid = (user or {}).get("id") or 0
    with _lock:
        _load()
        st = _last.setdefault(uid, [0.0, []])
        st[1] = [t for t in st[1] if now - t < 3600]
        if now - st[0] < MIN_GAP_S or len(st[1]) >= MAX_PER_HOUR:
            return False
        st[0] = now
        st[1].append(now)
        rec = clean(body)
        rec["ts"] = int(now)
        rec["user"] = _s((user or {}).get("username"), 40)
        _recent.append(rec)
        try:
            with open(_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, separators=(",", ":")) + "\n")
            if len(_recent) >= MAX_KEEP and int(now) % 20 == 0:        # keep the file short now and then
                _path().write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in _recent), encoding="utf-8")
        except OSError:
            log.debug("playback report file", exc_info=True)
    try:                                                 # 2.7.6: a bad stream is an admin alert on the phone (rate-limited by push)
        if rec["stalls"] >= 3 or rec["stall_s"] >= 10 or any(e.get("fatal") for e in rec["errors"]):
            from . import push
            push.emit("playback_problem", "%s had trouble playing" % (rec["user"] or "A viewer"),
                      "%s: %d stalls, %.0f s waiting" % (rec["title"] or "a video", rec["stalls"], rec["stall_s"]),
                      {"item": rec["item"], "user": rec["user"], "stalls": rec["stalls"], "mode": rec["mode"]},
                      key="%s:%s" % (rec["user"], rec["item"]))
    except Exception:
        log.debug("playback push", exc_info=True)
    return True


def recent(limit=50) -> list:
    with _lock:
        _load()
        return list(_recent)[-max(1, min(int(limit or 50), MAX_KEEP)):][::-1]


def summary() -> dict:
    rows = recent(MAX_KEEP)
    out = {"reports": len(rows), "stalls": sum(r["stalls"] for r in rows), "with_problems": sum(1 for r in rows if r["stalls"] or r["errors"] or (r["frames"] and r["dropped"] * 20 > r["frames"]))}
    return out
