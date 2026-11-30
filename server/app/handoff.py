"""2.7.6: sign the Movinite Settings phone app in from the Movinite player app, without typing a password.

    1. The admin is signed in to the player app. It calls POST /api/handoff/start {device_id}; the server answers with a short
       one-time code (valid 2 minutes) that is tied to that phone's device_id.
    2. The player opens the Settings app with the server address + code (deep link or Android intent).
    3. The Settings app calls POST /api/handoff/redeem {code, device_id, device_name} and gets a long-lived, revocable device
       token (a normal session named "Movinite Settings . <phone>", listed and revocable under Account > Devices).

Codes live in memory only (a server restart simply makes an unused code invalid) and only their hash is held. Admins only.
"""
import hashlib
import hmac
import secrets
import threading
import time

from . import auth, push

CODE_TTL_S = 120
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # no 0/O/1/I: it can be read aloud or typed if it ever has to be
CODE_LEN = 12
MAX_OPEN_PER_USER = 3
START_PER_MIN = 6

_lock = threading.Lock()
_codes = {}              # sha256(code) -> {user_id, device_id, exp}
_starts = {}             # user_id -> [times]


def _h(code):
    return hashlib.sha256(("movinite-handoff:" + code).encode()).hexdigest()


def _norm(code):
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def _valid_device(v):
    return push._valid_id(v)


def _sweep(now):
    for k in [k for k, v in _codes.items() if v["exp"] <= now]:
        _codes.pop(k, None)


def start(user, device_id):
    """-> {code, expires_in}. Raises PermissionError / ValueError / OverflowError (too many) for the route to map."""
    if not user.get("is_admin"):
        raise PermissionError("Only an admin can set up Movinite Settings")
    did = _valid_device(device_id)
    if not did:
        raise ValueError("device_id must be 8 to 64 letters, digits, - or _")
    now = time.time()
    with _lock:
        _sweep(now)
        t = [x for x in _starts.get(user["id"], []) if now - x < 60]
        if len(t) >= START_PER_MIN:
            raise OverflowError("Too many codes requested; wait a minute")
        t.append(now)
        _starts[user["id"]] = t
        mine = [k for k, v in _codes.items() if v["user_id"] == user["id"]]
        for k in mine[:max(0, len(mine) - (MAX_OPEN_PER_USER - 1))]:      # keep the newest few; an old code is replaced
            _codes.pop(k, None)
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
        _codes[_h(code)] = {"user_id": user["id"], "device_id": did, "exp": now + CODE_TTL_S}
    return {"code": code, "expires_in": CODE_TTL_S}


def redeem(code, device_id, device_name, ip=None, ua=None):
    """-> (user row dict, token). Raises LookupError for any bad / reused / expired / mismatched code (one message on
    purpose), PermissionError for a non-admin. A wrong device_id burns the code."""
    c = _norm(code)
    did = _valid_device(device_id)
    now = time.time()
    with _lock:
        _sweep(now)
        e = _codes.pop(_h(c), None) if len(c) == CODE_LEN else None      # one-time: gone the moment it is looked at
    if not e or e["exp"] <= now or not did or not hmac.compare_digest(e["device_id"], did):
        raise LookupError("That code is not valid. Ask the player app for a new one")
    from . import db
    u = db.row("SELECT * FROM users WHERE id=?", (e["user_id"],))
    if not u:
        raise LookupError("That code is not valid. Ask the player app for a new one")
    if auth.norm_role(u.get("role"), u.get("is_admin")) != "admin":
        raise PermissionError("Only an admin can use Movinite Settings")
    if u.get("must_change_pw"):
        raise PermissionError("Change your password in the player app first")
    tok = auth.new_device_session(u["id"], device_name, ip=ip, ua=ua)
    return u, tok


def open_codes():
    with _lock:
        _sweep(time.time())
        return len(_codes)
