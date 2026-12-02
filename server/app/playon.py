"""2.9.10: "Play on TV" (MS-103). One signed-in device asks another device of the same account to play a title.

The server only carries a small command; the target plays the file itself. Nothing is stored: listeners and
commands live in memory (one uvicorn process). Every function here runs on the event loop, so no locks, and a
waiting device costs no thread.

A device (a TV) keeps one long poll open on `listen`. It counts as online while a poll is open or ended less than
ONLINE_S ago. `send` queues a command for a device and wakes its poll; a command is handed out once, and one that
is not picked up within EXPIRE_S becomes `expired`.
"""
import asyncio
import re
import secrets
import time

WAIT_MAX_S = 25          # Cloudflare is in front of the public names; keep each poll well under its limit
ONLINE_S = 40
EXPIRE_S = 30
KEEP_S = 600             # how long a finished command can still be asked about
MAX_DEVICES = 20         # per account
ACTIONS = ("play", "pause", "resume", "seek", "stop")     # only `play` is used so far; the rest keep the shape open
RE_DEVICE = re.compile(r"^[A-Za-z0-9._:\-]{1,64}$")

_devs = {}      # (user_id, device) -> dict
_cmds = {}      # id -> dict
_now = time.time
_stopping = False


class Refused(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _text(v, n):
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(v if v is not None else "")).strip()[:n]


def _num(v, default=0.0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if f == f and abs(f) != float("inf") else default


def device_id(v):
    v = str(v or "").strip()
    if not RE_DEVICE.match(v):
        raise Refused(400, "Bad device id")
    return v


def _playing(p):
    if not isinstance(p, dict):
        return None
    try:
        item_id = int(p.get("item_id"))
    except (TypeError, ValueError):
        return None
    out = {"item_id": item_id, "position_s": max(0.0, _num(p.get("position_s"))), "paused": bool(p.get("paused"))}
    if p.get("title"):
        out["title"] = _text(p.get("title"), 120)
    return out


def _online(d, now):
    return d["open"] > 0 or now - d["last"] < ONLINE_S


def _prune(now):
    for k in [k for k, d in _devs.items() if d["open"] <= 0 and now - d["last"] > 3600]:
        del _devs[k]
    for k in [k for k, c in _cmds.items() if now - c["created"] > KEEP_S]:
        del _cmds[k]


def _expire(c, now):
    if c["state"] == "queued" and now - c["created"] > EXPIRE_S:
        c["state"] = "expired"
        c["detail"] = "The TV did not pick it up"
        d = _devs.get((c["user_id"], c["target"]))
        if d and c["id"] in d["queue"]:
            d["queue"].remove(c["id"])


def _take(d, now):
    """The next command waiting for this device that has not expired, marked delivered; else None."""
    while d["queue"]:
        c = _cmds.get(d["queue"].pop(0))
        if not c:
            continue
        _expire(c, now)
        if c["state"] != "queued":
            continue
        c["state"] = "delivered"
        c["delivered"] = now
        return dict(c["command"], id=c["id"])
    return None


async def listen(user_id, body):
    """Register / refresh the device and wait up to wait_s for a command. Returns the command dict or None."""
    body = body if isinstance(body, dict) else {}
    dev = device_id(body.get("device"))
    now = _now()
    _prune(now)
    key = (int(user_id), dev)
    d = _devs.get(key)
    if d is None:
        if sum(1 for (uid, _x) in _devs if uid == int(user_id)) >= MAX_DEVICES:
            raise Refused(429, "Too many devices are listening on this account")
        d = _devs[key] = {"device": dev, "open": 0, "last": now, "queue": [], "ev": asyncio.Event()}
    d["name"] = _text(body.get("name"), 60) or "TV"
    d["kind"] = re.sub(r"[^a-z0-9_-]", "", str(body.get("kind") or "tv").lower())[:16] or "tv"
    d["app_version"] = _text(body.get("app_version"), 24)
    d["playing"] = _playing(body.get("playing"))
    d["last"] = now
    wait = min(float(WAIT_MAX_S), max(0.0, _num(body.get("wait_s"), WAIT_MAX_S)))
    deadline = now + wait
    d["open"] += 1
    try:
        while True:
            cmd = _take(d, _now())
            if cmd is not None:
                return cmd
            left = deadline - _now()
            if left <= 0 or _stopping:
                return None
            d["ev"].clear()
            try:
                await asyncio.wait_for(d["ev"].wait(), left)
            except asyncio.TimeoutError:
                return None
    finally:
        d["open"] -= 1
        d["last"] = _now()


def requeue(user_id, cmd_id):
    """The poll that took a command had already been dropped by its client: hand the command out again."""
    c = _cmds.get(cmd_id)
    if not c or c["user_id"] != int(user_id) or c["state"] != "delivered":
        return
    d = _devs.get((c["user_id"], c["target"]))
    if not d:
        return
    c["state"] = "queued"
    d["queue"].insert(0, c["id"])
    d["ev"].set()


def targets(user_id, self_device=""):
    now = _now()
    out = []
    for (uid, dev), d in _devs.items():
        if uid != int(user_id) or dev == (self_device or "") or not _online(d, now):
            continue
        out.append({"device": dev, "name": d["name"], "kind": d["kind"], "online": True, "playing": d["playing"],
                    "app_version": d["app_version"]})
    out.sort(key=lambda x: (x["name"].lower(), x["device"]))
    return out


def send(user_id, body, default_from=""):
    """Queue a command for one of this account's listening devices. The caller has already checked the item."""
    body = body if isinstance(body, dict) else {}
    target = device_id(body.get("target"))
    action = str(body.get("action") or "play")
    if action not in ACTIONS:
        raise Refused(400, "Unknown action")
    now = _now()
    _prune(now)
    d = _devs.get((int(user_id), target))
    if not d or not _online(d, now):
        raise Refused(404, "That TV is not listening. Open MOXMUS on the TV first.")
    item_id = None
    if body.get("item_id") is not None:
        try:
            item_id = int(body.get("item_id"))
        except (TypeError, ValueError):
            raise Refused(400, "Bad item id")
    if action == "play" and item_id is None:
        raise Refused(400, "item_id is needed to play")
    from_start = bool(body.get("from_start"))
    try:
        audio = int(body.get("audio") or 0)
    except (TypeError, ValueError):
        audio = 0
    cmd = {"action": action, "item_id": item_id, "start_s": 0.0 if from_start else max(0.0, _num(body.get("start_s"))),
           "from_start": from_start, "audio": audio, "sub": _text(body.get("sub"), 32),
           "from": _text(body.get("from"), 60) or _text(default_from, 60)}
    # a newer `play` replaces one that is still waiting for the same device
    if action == "play":
        for cid in list(d["queue"]):
            old = _cmds.get(cid)
            if old and old["state"] == "queued" and old["command"]["action"] == "play":
                old["state"] = "expired"
                old["detail"] = "Replaced by a newer request"
                d["queue"].remove(cid)
    cid = secrets.token_urlsafe(12)
    _cmds[cid] = {"id": cid, "user_id": int(user_id), "target": target, "state": "queued", "detail": "",
                  "created": now, "command": cmd}
    d["queue"].append(cid)
    d["ev"].set()
    return cid


def ack(user_id, body):
    body = body if isinstance(body, dict) else {}
    c = _cmds.get(str(body.get("id") or ""))
    if not c or c["user_id"] != int(user_id):
        raise Refused(404, "No such command")
    state = str(body.get("state") or "")
    if state not in ("playing", "failed"):
        raise Refused(400, "state must be playing or failed")
    if c["state"] in ("delivered", "playing", "failed"):
        c["state"] = state
        c["detail"] = _text(body.get("detail"), 200)
    return {"ok": True, "state": c["state"]}


def status(user_id, cmd_id):
    c = _cmds.get(str(cmd_id or ""))
    if not c or c["user_id"] != int(user_id):
        raise Refused(404, "No such command")
    _expire(c, _now())
    return {"state": c["state"], "detail": c["detail"]}


def stop():
    """The server is shutting down: answer every open poll now, so a waiting TV does not hold up the restart."""
    global _stopping
    _stopping = True
    for d in _devs.values():
        d["ev"].set()


def hook_shutdown(loop):
    """Chain onto the process's SIGTERM / SIGINT handlers (uvicorn's). uvicorn waits for open requests before it runs
    the app's shutdown hooks, so the polls have to be told at the signal itself. Main thread only; best effort."""
    import signal

    def chain(old):
        def handler(signum, frame):
            try:
                loop.call_soon_threadsafe(stop)
            except Exception:
                pass
            if callable(old):
                old(signum, frame)
        return handler
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            old = signal.getsignal(sig)
            if callable(old):
                signal.signal(sig, chain(old))
        except Exception:
            pass


def open_listeners():
    return sum(d["open"] for d in _devs.values())


def _reset():
    global _stopping
    _stopping = False
    _devs.clear()
    _cmds.clear()
