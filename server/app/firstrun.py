"""2.12.1: the first-run setup wizard in the browser (MS-118).

A brand-new server has no users. Instead of the installer making an "admin" account with a random password, the
installer (and the service log, and a file only the service user / root can read) shows a one-time SETUP CODE. Whoever
opens the server in a browser must type that code first ("claim" the server), then creates the administrator and walks
through the rest of the setup steps. Progress lives on the server (settings key `firstrun_state`), so closing the page
resumes where it stopped.

Rules:
- The wizard is reachable only while setup is not finished: either the database has no users at all, or the
  administrator was made by this wizard and Finish has not been pressed yet. A server that already has users and no
  `firstrun_state` (every server installed or upgraded before 2.12.1) never sees it.
- The code stops working the moment any user exists. It is stored in data/secrets/setup-code (0600, service user);
  install.sh also copies it to <install dir>/SETUP_CODE (root, 0600).
- Wrong codes are rate limited per client address (FAILS_PER_IP in WINDOW_S) and for the whole server (FAILS_GLOBAL).
- A correct code gives a short-lived claim cookie (CLAIM_COOKIE, CLAIM_TTL_S); only that browser can create the admin.
"""
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time

from . import config, db, settings

log = logging.getLogger("media-server.firstrun")

CODE_FILE = config.DATA_DIR / "secrets" / "setup-code"
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L
CODE_LEN = 10
CLAIM_COOKIE = "ms_setup_claim"
CLAIM_TTL_S = 2 * 3600
WINDOW_S = 15 * 60
FAILS_PER_IP = 5
FAILS_GLOBAL = 30
STATE_KEY = "firstrun_state"
CLAIM_KEY = "firstrun_claim"

# the steps, in order (ids are stable: they are stored in firstrun_state and used by the page)
STEPS = ["claim", "admin", "https", "server", "libraries", "tmdb", "transcoding", "email", "remote", "people", "finish"]
REQUIRED = {"claim", "admin", "https", "libraries"}

_lock = threading.Lock()
_fails = {}          # ip -> [timestamps]
_fails_all = []      # timestamps


# ------------------------------------------------------------------------------------------------ state
def user_count():
    return db.row("SELECT COUNT(*) AS n FROM users")["n"]


def state():
    try:
        s = json.loads(settings.get(STATE_KEY, "") or "{}")
        return s if isinstance(s, dict) else {}
    except ValueError:
        return {}


def save_state(s):
    settings.put(STATE_KEY, json.dumps(s, separators=(",", ":"), sort_keys=True))


def active():
    """True while the wizard may be shown. Never for a server that had users before 2.12.1 (no firstrun_state)."""
    if user_count() == 0:
        return True
    s = state()
    return bool(s.get("by_wizard")) and not s.get("finished_at")


def begin_after_admin(uid):
    """The wizard (or the legacy /api/setup with a code) just made the first administrator."""
    s = state()
    now = int(time.time())
    s.update({"by_wizard": True, "admin_id": int(uid), "admin_at": now, "started_at": s.get("started_at") or now,
              "step": "https", "done": sorted(set(s.get("done") or []) | {"claim", "admin"}), "skipped": s.get("skipped") or []})
    save_state(s)
    forget_code()
    settings.put(CLAIM_KEY, "")


def mark(step, done=False, skipped=False, at=None):
    if step not in STEPS:
        raise ValueError("unknown step")
    s = state()
    d, k = set(s.get("done") or []), set(s.get("skipped") or [])
    if done:
        d.add(step); k.discard(step)
    if skipped:
        if step in REQUIRED:
            raise ValueError("This step can't be skipped")
        k.add(step); d.discard(step)
    s["done"], s["skipped"] = sorted(d), sorted(k)
    if at and at in STEPS:
        s["step"] = at
    save_state(s)
    return s


def finish():
    s = state()
    s["finished_at"] = int(time.time())
    s["step"] = "finish"
    s["done"] = sorted(set(s.get("done") or []) | {"finish"})
    save_state(s)
    return s


# ------------------------------------------------------------------------------------------------ the setup code
def _norm(code):
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def fmt(code):
    c = _norm(code)
    return c[:5] + "-" + c[5:] if len(c) == CODE_LEN else c


def _new_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))


def _write_code(code):
    CODE_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(CODE_FILE.parent, 0o700)
    except OSError:
        pass
    tmp = CODE_FILE.with_name(CODE_FILE.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (fmt(code) + "\n").encode())
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CODE_FILE)


def read_code():
    try:
        c = _norm(CODE_FILE.read_text())
        return c if len(c) == CODE_LEN and all(ch in ALPHABET for ch in c) else None
    except OSError:
        return None


def ensure_code(new=False):
    """The current setup code (made when missing), or None when the server already has users (then the file is gone)."""
    with _lock:
        if user_count() > 0:
            forget_code()
            return None
        c = None if new else read_code()
        if not c:
            c = _new_code()
            _write_code(c)
            settings.put(CLAIM_KEY, "")   # a new code ends earlier claims
        return c


def forget_code():
    try:
        CODE_FILE.unlink()
    except OSError:
        pass


def _prune(now):
    for ip in list(_fails):
        _fails[ip] = [t for t in _fails[ip] if now - t < WINDOW_S]
        if not _fails[ip]:
            del _fails[ip]
    _fails_all[:] = [t for t in _fails_all if now - t < 3600]


def locked_for(ip):
    """Seconds until this address may try again (0 = it may try now)."""
    now = time.time()
    with _lock:
        _prune(now)
        mine = _fails.get(ip or "?", [])
        wait = 0
        if len(mine) >= FAILS_PER_IP:
            wait = int(mine[0] + WINDOW_S - now) + 1
        if len(_fails_all) >= FAILS_GLOBAL:
            wait = max(wait, int(_fails_all[0] + 3600 - now) + 1)
        return max(0, wait)


def tries_left(ip):
    with _lock:
        return max(0, FAILS_PER_IP - len(_fails.get(ip or "?", [])))


def check_code(code, ip):
    """'ok' | 'wrong' | 'locked' | 'used' (the server already has users)."""
    if user_count() > 0:
        return "used"
    if locked_for(ip):
        return "locked"
    cur = read_code() or ensure_code()
    good = bool(cur) and hmac.compare_digest(_norm(code).encode(), cur.encode())
    if good:
        with _lock:
            _fails.pop(ip or "?", None)
        return "ok"
    with _lock:
        now = time.time()
        _fails.setdefault(ip or "?", []).append(now)
        _fails_all.append(now)
    log.warning("first-run setup: wrong setup code from %s", ip or "?")
    return "wrong"


def reset_limits():
    with _lock:
        _fails.clear()
        _fails_all.clear()


# ------------------------------------------------------------------------------------------------ the claim cookie
def _h(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def new_claim():
    tok = secrets.token_urlsafe(32)
    settings.put(CLAIM_KEY, json.dumps({"h": _h(tok), "exp": int(time.time()) + CLAIM_TTL_S}))
    return tok


def claim_ok(tok):
    if not tok or user_count() > 0:
        return False
    try:
        c = json.loads(settings.get(CLAIM_KEY, "") or "{}")
    except ValueError:
        return False
    return bool(c.get("h")) and c.get("exp", 0) > time.time() and hmac.compare_digest(c["h"], _h(tok))


def announce(https_hint=""):
    """Server start: when nobody has an account yet, put the code in the service log (journalctl -u media-server)."""
    try:
        c = ensure_code()
    except Exception:
        log.exception("first-run setup code")
        return None
    if c:
        log.warning("FIRST-RUN SETUP: open this server in a browser%s and enter the setup code %s "
                    "(also in %s). It stops working once the administrator is created.",
                    (" (" + https_hint + ")") if https_hint else "", fmt(c), CODE_FILE)
    return c
