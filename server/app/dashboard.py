"""2.7.6: one combined, admin-only snapshot for the Movinite Settings app's home screen (GET /api/settings/dashboard).
Cheap enough to poll every few seconds: cached counts are plain COUNT(*) queries, system numbers come from sysstat's sampler."""
import shutil
import time

from . import config, db, fed, handoff, push, settings, sysstat
from .version import __version__

_STARTED = time.time()


def _libraries():
    counts = {r["library_id"]: r["n"] for r in db.rows("SELECT library_id, COUNT(*) n FROM items GROUP BY library_id")}
    out = []
    total = 0
    scanning = 0
    try:
        from . import scanner
        status = dict(scanner.status)
    except Exception:
        status = {}
    for l in db.rows("SELECT id, name, kind FROM libraries ORDER BY name COLLATE NOCASE"):
        n = counts.get(l["id"], 0)
        total += n
        st = status.get(l["id"])
        state = (st.get("state") if isinstance(st, dict) else getattr(st, "state", None)) or "idle"
        busy = state in ("queued", "scanning")
        scanning += 1 if busy else 0
        out.append({"id": l["id"], "name": l["name"], "kind": l["kind"], "items": n, "scan": state if busy else "idle"})
    return {"count": len(out), "items": total, "scanning": scanning, "list": out}


def _pending():
    now = int(time.time())
    inv = db.rows("SELECT id, email, role, created_at, expires_at, sent_at FROM invites WHERE accepted_at IS NULL AND revoked_at IS NULL "
                  "AND expires_at>? ORDER BY created_at DESC LIMIT 20", (now,))
    codes = db.rows("SELECT id, label, created_at, expires_at FROM share_codes WHERE used_at IS NULL AND revoked_at IS NULL "
                    "AND expires_at>? ORDER BY created_at DESC LIMIT 20", (now,))
    return {"invites": len(inv), "share_codes": len(codes),
            "invite_list": [{"id": r["id"], "email": r["email"], "role": r["role"], "created_at": r["created_at"],
                             "expires_at": r["expires_at"], "sent": bool(r.get("sent_at"))} for r in inv[:5]],
            "share_code_list": [{"id": r["id"], "label": r.get("label"), "created_at": r["created_at"],
                                 "expires_at": r["expires_at"]} for r in codes[:5]]}


def _peers():
    out = []
    for p in db.rows("SELECT * FROM peers WHERE status IN ('active','revoked') ORDER BY name COLLATE NOCASE"):
        rl = db.row("SELECT COUNT(*) n, COALESCE(SUM(item_count),0) c FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL", (p["id"],)) or {}
        gl = db.row("SELECT COUNT(*) n FROM peer_grants WHERE peer_id=?", (p["id"],)) or {}
        state = p.get("remote_state") or "ok"
        out.append({"id": p["id"], "name": p["name"], "direction": p["direction"], "status": p["status"],
                    "state": state, "ok": p["status"] == "active" and state == "ok",
                    "last_seen": p.get("last_seen"), "last_error": (p.get("last_error") or None),
                    "live_streams": fed._active_peer_streams(p["id"]) if p["status"] == "active" else 0,
                    "libraries_they_share": rl.get("n", 0), "libraries_i_share": gl.get("n", 0)})
    return out


def _recent():
    rows = db.rows("SELECT id, ts, actor, kind, title, device FROM activity WHERE kind NOT IN ('play_progress') "
                   "ORDER BY id DESC LIMIT 15")
    return [{"id": r["id"], "ts": r["ts"], "kind": r["kind"], "who": r.get("actor"), "title": r.get("title"),
             "device": r.get("device")} for r in rows]


def build(user):
    from . import useractivity
    ss = sysstat.status()
    du = shutil.disk_usage(str(config.DATA_DIR))
    hw = dict(ss.get("hw") or {})
    reports = []
    try:
        from . import playstats
        now = time.time()
        reports = [r for r in playstats.recent(200) if now - r.get("ts", 0) < 86400]
    except Exception:
        pass
    return {
        "generated_at": int(time.time()),
        "server": {
            "name": fed.server_name(), "version": __version__, "started_at": int(_STARTED),
            "uptime_s": int(time.time() - _STARTED), "host_uptime_s": ss.get("uptime_s"),
            "cpu_percent": ss.get("cpu"), "cpus": ss.get("ncpu"), "load": ss.get("load"),
            "mem": ss.get("mem"), "disks": [{"name": d.get("name"), "total": d.get("total"), "used": d.get("used"),
                                             "free": d.get("free")} for d in (ss.get("disks") or [])],
            "data_disk_free_gb": round(du.free / 1e9, 1), "data_disk_total_gb": round(du.total / 1e9, 1),
            "transcode": {"streams": ss.get("streams", 0), "hw_streams": hw.get("streams", 0), "hw_mode": hw.get("mode"),
                          "hw_method": hw.get("method"), "hw_label": hw.get("label"), "hw_name": hw.get("name")},
            "background": ss.get("background"),
        },
        "now_playing": fed.merge_now_playing(),
        "libraries": _libraries(),
        "recent_activity": _recent(),
        "pending": _pending(),
        "peers": _peers(),
        "problems": {"playback_reports_24h": len(reports),
                     "latest": [{"ts": r["ts"], "user": r.get("user"), "title": r.get("title"), "stalls": r.get("stalls"),
                                 "stall_s": r.get("stall_s")} for r in reports[:3]]},
        "push": {"cursor": push.latest_cursor(), "kinds": push.KINDS, "devices": len(push.list_devices(user))},
        "handoff": {"open_codes": handoff.open_codes()},
    }
