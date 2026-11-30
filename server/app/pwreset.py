"""2.7: password reset.

- Forgot password (public): username or email -> one message with a link and an 8-character TV code, valid 1 hour.
  The answer is always the same, whether or not the account exists, has an email, or is turned off.
- Admin (Settings > Users): a temporary password (shown once) or a reset link + code, valid 24 hours.
- Tokens and codes are stored only as sha256("pwreset1:" + value); single use; a new request for the same user
  ends earlier unused ones; redeeming ends every session of that user and signs this device in.
- Mail goes out through the server-wide SMTP account (mailer.send), never through one admin's Connect Gmail,
  and only when Settings > Email > Public address is set (a link is never built from an anonymous Host header).
"""
import hashlib
import hmac
import html as _html
import secrets
import threading
import time
from urllib.parse import urlparse

from . import auth, db, mailer, settings, useractivity

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0 O 1 I
CODE_LEN = 8
FORGOT_TTL = 3600
ADMIN_TTL = 24 * 3600
GENERIC_MESSAGE = "If that account has an email address on file, we sent a message."
INVALID = "This reset link isn't valid any more. Ask for a new one."
MIN_REQUEST_SECONDS = 0.4

REQ_IP_LIMIT, REQ_IP_WINDOW = 5, 15 * 60
REQ_ID_LIMIT, REQ_ID_WINDOW = 3, 60 * 60
BAD_IP_LIMIT, BAD_IP_WINDOW = 10, 15 * 60
BAD_ALL_LIMIT, BAD_ALL_WINDOW = 200, 60 * 60

_hits = {}
_lock = threading.Lock()


class ResetError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.msg, self.status = msg, status


def _h(value):
    return hashlib.sha256(("pwreset1:" + (value or "")).encode()).hexdigest()


def norm_code(value):
    return "".join(ch for ch in (value or "").upper() if ch.isalnum())


def display_code(code):
    c = norm_code(code)
    return "%s-%s" % (c[:4], c[4:]) if len(c) == CODE_LEN else c


def new_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))


def _count(bucket, key, window, add=True):
    """Hits in the window for bucket:key (adds one when add=True)."""
    now = time.time()
    k = "%s:%s" % (bucket, key)
    with _lock:
        lst = [t for t in _hits.get(k, []) if now - t < window]
        if add:
            lst.append(now)
        _hits[k] = lst
        if len(_hits) > 6000:
            for kk in [kk for kk, v in _hits.items() if not v or now - v[-1] > 3600]:
                _hits.pop(kk, None)
        return len(lst)


def reset_limits():
    """Test helper."""
    with _lock:
        _hits.clear()


def public_url():
    return (settings.get("public_url", "") or "").strip().rstrip("/")


def mail_ready():
    """Can this server email a reset? Needs the server-wide SMTP account (not one admin's Connect Gmail)."""
    try:
        return bool(mailer.configured())
    except Exception:
        return False


def mode():
    return "mail" if mail_ready() else "ask_admin"


def server_name():
    n = (settings.get("server_name", "") or "").strip()
    return "MOXMUS" if n in ("", "Movinite") else n      # 2.8.5: the old default name follows the rename


def mask(username):
    u = username or ""
    if len(u) <= 2:
        return u[:1] + "*"
    return u[0] + "*" * min(len(u) - 2, 6) + u[-1]


# ---- create / find / redeem --------------------------------------------------------------
def create(user_id, kind, created_by=None, ttl=FORGOT_TTL, ip=None):
    """Returns (id, raw_token, raw_code). Earlier unused resets of the user stop working."""
    now = int(time.time())
    for _ in range(5):
        tok = secrets.token_urlsafe(32)
        code = new_code()
        try:
            with db.tx() as c:
                c.execute("UPDATE password_resets SET expires_at=? WHERE user_id=? AND used_at IS NULL AND expires_at>?",
                          (now, user_id, now))
                cur = c.execute("INSERT INTO password_resets(user_id,token_hash,code_hash,created_at,expires_at,created_by,kind,request_ip) "
                                "VALUES(?,?,?,?,?,?,?,?)",
                                (user_id, _h(tok), _h(norm_code(code)), now, now + int(ttl), created_by, kind, ip))
                return cur.lastrowid, tok, code
        except Exception as e:   # UNIQUE collision on the code: draw again
            last = e
    raise last


def find(value):
    """The open reset row (and its user) for a link token or an 8-character code, or None."""
    v = (value or "").strip()
    if not v:
        return None
    now = int(time.time())
    hashes = {_h(v)}
    nc = norm_code(v)
    if len(nc) == CODE_LEN:
        hashes.add(_h(nc))
    for hv in hashes:
        r = db.row("SELECT r.*, u.username, u.disabled_at FROM password_resets r JOIN users u ON u.id=r.user_id "
                   "WHERE (r.token_hash=? OR r.code_hash=?) AND r.used_at IS NULL AND r.expires_at>?", (hv, hv, now))
        if r and not r.get("disabled_at"):
            return r
    return None


def _bad(ip):
    _count("bad", ip or "?", BAD_IP_WINDOW)
    _count("badall", "all", BAD_ALL_WINDOW)


def check_redeem_allowed(ip):
    if _count("bad", ip or "?", BAD_IP_WINDOW, add=False) >= BAD_IP_LIMIT or \
            _count("badall", "all", BAD_ALL_WINDOW, add=False) >= BAD_ALL_LIMIT:
        raise ResetError("Too many tries; wait a few minutes", 429)


def preview(value, ip=None):
    check_redeem_allowed(ip)
    r = find(value)
    if not r:
        _bad(ip)
        raise ResetError(INVALID, 400)
    return {"ok": True, "username": mask(r["username"]), "expires_at": r["expires_at"]}


def confirm(value, new_password, ip=None, ua=None):
    """Set the chosen password. Returns (user_id, username, session_token)."""
    check_redeem_allowed(ip)
    r = find(value)
    if not r:
        _bad(ip)
        raise ResetError(INVALID, 400)
    if len(new_password or "") < 8:
        raise ResetError("Password must be at least 8 characters", 400)
    now = int(time.time())
    with db.tx() as c:   # claim first so a double submit cannot reset twice
        n = c.execute("UPDATE password_resets SET used_at=? WHERE id=? AND used_at IS NULL AND expires_at>?",
                      (now, r["id"], now)).rowcount
        if n:
            c.execute("UPDATE password_resets SET used_at=? WHERE user_id=? AND used_at IS NULL", (now, r["user_id"]))
    if not n:
        _bad(ip)
        raise ResetError(INVALID, 400)
    auth.set_password(r["user_id"], new_password, must_change=False)
    tok = auth.new_session(r["user_id"], ip, ua)
    useractivity.record("password_reset_completed", user={"id": r["user_id"], "username": r["username"]}, ip=ip,
                        device=auth._device_name(ua), detail={"method": "forgot" if r["kind"] == "forgot" else r["kind"]})
    return r["user_id"], r["username"], tok


# ---- forgot password (public) -------------------------------------------------------------
def request_reset(identifier, ip, ua=None):
    """Always returns the generic message (after about 0.4 s); raises ResetError(429) only for the per-IP limit."""
    t0 = time.time()
    ident = (identifier or "").strip().lower()[:254]
    if _count("req", ip or "?", REQ_IP_WINDOW) > REQ_IP_LIMIT:
        raise ResetError("Too many requests; wait a few minutes", 429)
    try:
        allowed = bool(ident) and _count("reqid", ident, REQ_ID_WINDOW) <= REQ_ID_LIMIT
        if allowed:
            _maybe_send(ident, ip, ua)
    except Exception:
        useractivity.record("password_reset_requested", ip=ip, detail={"result": "error"})
    left = MIN_REQUEST_SECONDS - (time.time() - t0)
    if left > 0:
        time.sleep(left)
    return {"ok": True, "message": GENERIC_MESSAGE}


def _maybe_send(ident, ip, ua):
    u = db.row("SELECT * FROM users WHERE username=?", (ident,))
    if not u and "@" in ident:
        u = db.row("SELECT * FROM users WHERE LOWER(email)=?", (ident,))
    if not u or u.get("disabled_at") or not (u.get("email") or "").strip():
        useractivity.record("password_reset_requested", ip=ip, device=auth._device_name(ua), detail={"result": "ignored"})
        return
    why = None
    base = public_url()
    if not mail_ready():
        why = "email_not_set_up"
    elif not base:
        why = "no_public_address"
    if why:
        useractivity.record("password_reset_requested", user=u, ip=ip, device=auth._device_name(ua), detail={"result": why})
        return
    _rid, tok, code = create(u["id"], "forgot", None, FORGOT_TTL, ip)
    try:
        deliver(u["email"], tok, code, FORGOT_TTL, base)
        useractivity.record("password_reset_requested", user=u, ip=ip, device=auth._device_name(ua), detail={"result": "sent"})
    except mailer.MailError as e:
        useractivity.record("password_reset_requested", user=u, ip=ip, device=auth._device_name(ua),
                            detail={"result": "send_failed", "reason": e.code})


# ---- mail ---------------------------------------------------------------------------------
def link_for(base, tok):
    return base.rstrip("/") + "/#/reset/" + tok


def _fmt_ttl(ttl):
    return "1 hour" if ttl == FORGOT_TTL else ("%d hours" % (ttl // 3600) if ttl % 3600 == 0 else "%d minutes" % (ttl // 60))


def compose(link, code, ttl, base):
    name = server_name()
    host = urlparse(base).netloc or base
    subject = "Reset your MOXMUS password on %s" % name
    text = ["Hi,", "",
            "Someone asked to reset the password for your account on %s (%s)." % (name, host), "",
            "Choose a new password:", link, "",
            "On a TV, enter this code on the sign-in screen instead: %s" % display_code(code), "",
            "This works once and expires in %s." % _fmt_ttl(ttl), "",
            "--",
            "If you didn't ask for this, you can ignore this email. Your password stays the same."]
    e = _html.escape
    logo = base.rstrip("/") + "/static/logo-full.png"
    html = """<!doctype html><html><body style="margin:0;padding:0;background:#0d0a14">
<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" style="background:#0d0a14;padding:24px 0"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%%;background:#151020;border:1px solid #2a2140;border-radius:16px;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<tr><td align="center" style="padding:28px 32px 8px"><img src="%(logo)s" width="180" alt="MOXMUS" style="display:block;border:0;max-width:180px;height:auto;color:#B07CFF;font-size:24px;font-weight:700"></td></tr>
<tr><td style="padding:8px 32px 6px;color:#f3eefc;font-size:20px;font-weight:600">Reset your password on %(name)s</td></tr>
<tr><td style="padding:0 32px 18px;color:#bfb4d6;font-size:15px;line-height:1.5">Someone asked to reset the password for your account on <span style="color:#B07CFF">%(host)s</span>.</td></tr>
<tr><td align="center" style="padding:0 32px 18px"><a href="%(link)s" style="display:inline-block;background:#8424EA;color:#ffffff;text-decoration:none;font-weight:600;font-size:16px;padding:13px 28px;border-radius:10px">Choose a new password</a></td></tr>
<tr><td style="padding:0 32px 8px;color:#bfb4d6;font-size:14px;line-height:1.5">On a TV, enter this code on the sign-in screen: <b style="color:#e9e3f5;font-size:18px;letter-spacing:2px">%(code)s</b></td></tr>
<tr><td style="padding:0 32px 22px;color:#8f84a8;font-size:12px;line-height:1.5;word-break:break-all">Or open this link: <a href="%(link)s" style="color:#B07CFF">%(link)s</a><br>This works once and expires in %(ttl)s.</td></tr>
<tr><td style="padding:16px 32px 26px;border-top:1px solid #2a2140;color:#6f6688;font-size:11px;line-height:1.5">If you didn't ask for this, you can ignore this email. Your password stays the same.</td></tr>
</table></td></tr></table></body></html>""" % {"logo": e(logo), "name": e(name), "host": e(host), "link": e(link),
                                                 "code": e(display_code(code)), "ttl": e(_fmt_ttl(ttl))}
    return subject, "\n".join(text) + "\n", html


def deliver(to_addr, tok, code, ttl, base):
    """Send through the server's SMTP account. Raises mailer.MailError."""
    subject, text, html = compose(link_for(base, tok), code, ttl, base)
    mailer.send(to_addr, subject, text, html, from_name=server_name(), msgid_domain=urlparse(base).hostname)


# ---- admin ---------------------------------------------------------------------------------
def generate_temp_password():
    alpha = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        pw = "".join(secrets.choice(alpha) for _ in range(14))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def admin_link(admin, target, send, link_base, ip=None):
    """Create a 24-hour link + code for target (a users row). Optionally email it.
    Returns {link, code, sent, via, error, expires_at}. link_base is the admin's own address as a fallback."""
    kind = "admin_email" if send else "admin_link"
    _rid, tok, code = create(target["id"], kind, admin["id"], ADMIN_TTL, ip)
    base = public_url() or link_base.rstrip("/")
    out = {"link": link_for(base, tok), "code": display_code(code), "sent": False, "via": None, "error": None,
           "expires_at": int(time.time()) + ADMIN_TTL, "method": "link"}
    if send:
        email = (target.get("email") or "").strip()
        if not email:
            out["error"] = "That person has no email address. Share the link or code instead."
        elif not mail_ready():
            out["error"] = "Email sending isn't set up (Settings > Email). Share the link or code instead."
        elif not public_url():
            out["error"] = "Set the public address in Settings > Email first, then send it. Share the link or code instead."
        else:
            try:
                deliver(email, tok, code, ADMIN_TTL, public_url())
                out["sent"], out["via"], out["method"] = True, "smtp", "email"
            except mailer.MailError as e:
                out["error"] = e.message
    useractivity.record("password_reset", user=admin, ip=ip,
                        detail={"username": target["username"],
                                "method": "admin_email" if out["sent"] else "admin_link"})
    return out
