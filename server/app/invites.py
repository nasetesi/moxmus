"""1.9: invite people by email.

- one-time token (32 random bytes); only its sha256 is stored; 7 days by default (24 h / 3 / 7 / 30 days)
- the invite carries the role (view | download) and the libraries (all, or a list)
- sent from the inviting admin's own Gmail when it is connected (gmail.py); otherwise the admin gets a
  Copy link / QR code to share it themselves
- accepting creates the account and signs the person in; wrong / used / expired links all get the same message
- 2.7: an invite has a kind. account (the 1.9 behaviour), server (only a share code for the person's own MOXMUS
  server) or both (one email with the code and the account link; whichever is used first retires the other).
"""
import hashlib
import html as _html
import json
import re
import secrets
import time
from datetime import datetime
from urllib.parse import urlparse

from . import auth, db, gmail, settings, useractivity

EXPIRY_CHOICES = {1: "24 hours", 3: "3 days", 7: "7 days", 30: "30 days"}
KINDS = ("account", "both", "server")
INVALID = "This invite isn't valid any more. Ask the person who invited you for a new one."
EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


class InviteError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.msg, self.status = msg, status


def thash(tok):
    return hashlib.sha256(("inv1:" + (tok or "")).encode()).hexdigest()


def valid_email(e):
    e = (e or "").strip()
    return bool(len(e) <= 254 and EMAIL_RE.match(e))


def server_name():
    n = (settings.get("server_name", "") or "").strip()
    return "MOXMUS" if n in ("", "Movinite") else n      # 2.8.5: the old default name follows the rename


def link_for(base_url, tok):
    return base_url.rstrip("/") + "/#/invite/" + tok


def _libs_for(ids):
    if ids is None:
        return None
    if isinstance(ids, dict):
        return ids
    ok = {r["id"] for r in db.rows("SELECT id FROM libraries")}
    return sorted({int(x) for x in ids if int(x) in ok})


def pack_libraries(all_libraries, libraries):
    """Store invite library access. null = all non-photo libraries; a list is explicit;
    {"all": true, "ids": [...]} is all non-photo libraries plus those photo ids."""
    ids = _libs_for(libraries) or []
    if all_libraries:
        if not ids:
            return None
        return {"all": True, "ids": ids}
    return ids


def unpack_libraries(raw):
    """Return (all_libraries, library_ids) from a stored invite.libraries value."""
    data = raw
    if isinstance(raw, str):
        data = json.loads(raw)
    if data is None:
        return True, []
    if isinstance(data, dict) and data.get("all"):
        ids = data.get("ids") or []
        return True, [int(x) for x in ids]
    if isinstance(data, list):
        return False, [int(x) for x in data]
    return True, []


def create(admin, email, role="view", libraries=None, note="", days=7, kind="account", all_libraries=None):
    email = (email or "").strip()
    if not valid_email(email):
        raise InviteError("Enter a valid email address")
    role = role if role in ("view", "download") else "view"
    kind = kind if kind in KINDS else "account"
    # a server-only invite is for someone who may already have an account here: only the account paths check
    if kind != "server" and db.row("SELECT id FROM users WHERE email=?", (email,)):
        raise InviteError("Someone with that email already has an account", 409)
    days = int(days) if int(days or 7) in EXPIRY_CHOICES else 7
    if all_libraries is None:
        all_libraries = libraries is None
    packed = pack_libraries(all_libraries, libraries)
    if packed is not None and packed == [] and kind != "server":
        raise InviteError("Pick at least one library, or choose All libraries")
    note = (note or "").strip()[:500]
    tok = secrets.token_urlsafe(32)
    now = int(time.time())
    with db.tx() as c:
        # a fresh invite to the same address replaces any pending one
        old = c.execute("SELECT share_code_id FROM invites WHERE email=? AND accepted_at IS NULL AND revoked_at IS NULL "
                        "AND share_code_id IS NOT NULL", (email,)).fetchall()
        for o in old:   # the replaced invite's share code stops working too
            c.execute("UPDATE share_codes SET revoked_at=? WHERE id=? AND used_at IS NULL AND revoked_at IS NULL", (now, o[0]))
        c.execute("UPDATE invites SET revoked_at=? WHERE email=? AND accepted_at IS NULL AND revoked_at IS NULL", (now, email))
        cur = c.execute("INSERT INTO invites(token_hash,email,role,libraries,note,created_by,created_at,expires_at,kind) "
                        "VALUES(?,?,?,?,?,?,?,?,?)", (thash(tok), email, role, json.dumps(packed) if packed is not None else None,
                                                       note or None, admin["id"], now, now + days * 86400, kind))
        iid = cur.lastrowid
    useractivity.record("invite_created", user=admin, detail={"email": email, "role": role, "days": days, "kind": kind})
    return iid, tok


def attach_share(admin, iid, email, base_url, share_body, days):
    """Create the share code that goes in the same email and remember it on the invite."""
    from . import fed
    body = dict(share_body or {})
    body["ttl"] = int(days) * 86400
    body.setdefault("label", "Invite for %s" % email)
    share = fed.create_share_code(admin, body, base_url, invite_id=iid, email=email)
    with db.tx() as c:
        c.execute("UPDATE invites SET share_code_id=? WHERE id=?", (share["id"], iid))
    return share


def _retire_share(iid, c=None):
    def _go(cc):
        cc.execute("UPDATE share_codes SET revoked_at=? WHERE invite_id=? AND used_at IS NULL AND revoked_at IS NULL",
                   (int(time.time()), iid))
    if c is not None:
        _go(c)
    else:
        with db.tx() as cc:
            _go(cc)


def renew(admin, iid, base_url=""):
    """Resend: a fresh link (and, for a share invite, a fresh code; the old one stops working). Returns (token, share)."""
    inv = db.row("SELECT * FROM invites WHERE id=?", (iid,))
    if not inv or inv["accepted_at"]:
        raise InviteError("That invite can't be resent", 404)
    tok = secrets.token_urlsafe(32)
    now = int(time.time())
    days = max(1, round((inv["expires_at"] - inv["created_at"]) / 86400))
    share = None
    if inv.get("kind") in ("both", "server"):
        old = db.row("SELECT * FROM share_codes WHERE id=?", (inv.get("share_code_id"),)) if inv.get("share_code_id") else None
        body = {}
        if old:
            body = {"libraries": json.loads(old["libraries"] or "[]"), "perms": old["perms"]}
            try:
                body.update(json.loads(old["limits"] or "{}"))
            except Exception:
                pass
            body.pop("can_download", None)
        if not body.get("libraries"):
            body["libraries"] = [r["id"] for r in db.rows("SELECT id FROM libraries WHERE kind<>'photos'")]
        _retire_share(iid)
    with db.tx() as c:
        c.execute("UPDATE invites SET token_hash=?, created_at=?, expires_at=?, revoked_at=NULL, send_error=NULL WHERE id=?",
                  (thash(tok), now, now + days * 86400, iid))
    if inv.get("kind") in ("both", "server"):
        share = attach_share(admin, iid, inv["email"], base_url, body, days)
    return tok, share


def revoke(admin, iid):
    with db.tx() as c:
        n = c.execute("UPDATE invites SET revoked_at=? WHERE id=? AND accepted_at IS NULL AND revoked_at IS NULL",
                      (int(time.time()), iid)).rowcount
        if n:
            _retire_share(iid, c)
    if n:
        inv = db.row("SELECT email FROM invites WHERE id=?", (iid,))
        useractivity.record("invite_revoked", user=admin, detail={"email": inv and inv["email"]})
    return n


def state(inv, now=None):
    now = now or time.time()
    if inv.get("accepted_at"):
        return "accepted"
    if inv.get("revoked_at"):
        return "revoked"
    if inv["expires_at"] < now:
        return "expired"
    return "pending"


def list_all():
    names = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM libraries")}
    users = {r["id"]: r["username"] for r in db.rows("SELECT id, username FROM users")}
    peers = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM peers")}
    codes = {r["id"]: r for r in db.rows("SELECT id, used_at, revoked_at, expires_at FROM share_codes")}
    out = []
    for r in db.rows("SELECT * FROM invites ORDER BY created_at DESC LIMIT 500"):
        r.pop("token_hash", None)
        all_flag, libs = unpack_libraries(r.get("libraries"))
        r["all_libraries"] = all_flag
        r["libraries"] = None if (all_flag and not libs) else libs
        r["library_names"] = None if (all_flag and not libs) else [names.get(i, "?") for i in libs]
        r["state"] = state(r)
        r["created_by_name"] = users.get(r.get("created_by"))
        r["accepted_username"] = users.get(r.get("accepted_user_id"))
        r["accepted_peer"] = peers.get(r.get("accepted_peer_id"))
        sc = codes.get(r.get("share_code_id"))
        r["share_state"] = None if not sc else ("used" if sc["used_at"] else ("revoked" if sc["revoked_at"] else
                                                 ("expired" if sc["expires_at"] <= time.time() else "pending")))
        out.append(r)
    return out


def lookup(tok):
    if not tok or len(tok) > 200:
        return None
    inv = db.row("SELECT * FROM invites WHERE token_hash=?", (thash(tok),))
    if not inv or state(inv) != "pending" or inv.get("kind") == "server":
        return None
    return inv


def preview(tok):
    inv = lookup(tok)
    if not inv:
        raise InviteError(INVALID, 404)
    by = db.row("SELECT username FROM users WHERE id=?", (inv["created_by"],))
    g = db.row("SELECT display_name FROM gmail_accounts WHERE user_id=?", (inv["created_by"],))
    all_flag, libs = unpack_libraries(inv.get("libraries"))
    names = [r["name"] for r in db.rows("SELECT name FROM libraries " + ("WHERE id IN (%s)" % ",".join(str(int(i)) for i in libs) if libs else "") + " ORDER BY name")] if libs else []
    return {"server": server_name(), "inviter": (g and g["display_name"]) or (by and by["username"]) or "An admin",
            "email": inv["email"], "role": inv["role"], "role_label": auth.ROLE_LABEL.get(inv["role"], inv["role"]),
            "libraries": names, "all_libraries": all_flag, "note": inv.get("note"), "expires_at": inv["expires_at"]}


def accept(tok, username, password):
    username = (username or "").strip()
    inv = lookup(tok)
    if not inv:
        raise InviteError(INVALID, 404)
    if not re.match(r"^[A-Za-z0-9._@-]{2,64}$", username):
        raise InviteError("Usernames are 2-64 characters: letters, numbers, . _ - @")
    if len(password or "") < 8:
        raise InviteError("Password must be at least 8 characters")
    if db.row("SELECT id FROM users WHERE username=?", (username,)):
        raise InviteError("That username is taken; pick another", 409)
    if db.row("SELECT id FROM users WHERE email=?", (inv["email"],)):
        raise InviteError("Someone with that email already has an account", 409)
    all_flag, libs = unpack_libraries(inv.get("libraries"))
    now = int(time.time())
    with db.tx() as c:   # claim the invite first so a double submit can't create two accounts
        n = c.execute("UPDATE invites SET accepted_at=?, accepted_via='account' WHERE id=? AND accepted_at IS NULL "
                      "AND revoked_at IS NULL AND expires_at>?", (now, inv["id"], now)).rowcount

    if not n:
        raise InviteError(INVALID, 404)
    try:
        uid = auth.create_user(username, password, role=inv["role"], email=inv["email"], all_libraries=all_flag,
                               libraries=libs, invited_by=inv["created_by"])
    except Exception:
        with db.tx() as c:
            c.execute("UPDATE invites SET accepted_at=NULL, accepted_via=NULL WHERE id=?", (inv["id"],))
        raise
    with db.tx() as c:
        c.execute("UPDATE invites SET accepted_user_id=? WHERE id=?", (uid, inv["id"]))
        _retire_share(inv["id"], c)          # the other path of a combined invite stops working
    useractivity.record("invite_accepted", user={"id": uid, "username": username}, detail={"email": inv["email"], "role": inv["role"]})
    return uid


# ---------------------------------------------------------------- the email
def _fmt_expiry(ts):
    try:
        d = datetime.fromtimestamp(ts).astimezone()
        return d.strftime("%a, %b %-d at %-I:%M %p ") + (d.tzname() or "")
    except Exception:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def compose(inv, link, sender_name, base_url, share=None):
    """Returns (subject, text, html) for one invite. share: the share-code dict (fed.create_share_code) when the invite
    also, or only, carries a code for the person's own MOXMUS server."""
    p = urlparse(base_url)
    host = p.netloc or base_url
    who = (sender_name or "").strip() or "Someone you know"
    first = who.split()[0] if who != "Someone you know" else who
    kind = inv.get("kind") or "account"
    all_flag, libs = unpack_libraries(inv.get("libraries"))
    names = [r["name"] for r in db.rows("SELECT name FROM libraries WHERE id IN (%s) ORDER BY name" % ",".join(str(int(i)) for i in libs))] if libs else []
    if share and kind == "server":
        names = [l["name"] for l in share.get("libraries") or []]
    role_txt = "watch, and download for offline viewing" if inv["role"] == "download" else "watch"
    lib_txt = ", ".join(names) if names else "all of the libraries"
    exp = _fmt_expiry(inv["expires_at"])
    note = (inv.get("note") or "").strip()
    subject = "%s invited you to their MOXMUS" % first if kind != "server" else "%s shared their MOXMUS library with you" % first
    text = ["Hi,", ""]
    if kind == "server":
        text += ["%s shared the libraries on %s (%s) with your own MOXMUS server." % (who, server_name(), host), ""]
    else:
        text += ["%s invited you to watch movies and shows on %s (%s)." % (who, server_name(), host), ""]
    if note:
        text += ["Their note:", ""] + ["  > " + ln for ln in note.splitlines()] + [""]
    sh_link = (share or {}).get("link") or ""
    if share:
        text += ["IF YOU RUN YOUR OWN MOXMUS SERVER" if kind == "both" else "ADD IT TO YOUR SERVER",
                 "Add %s to your server. You don't need an account on theirs." % lib_txt,
                 "  Code: %s" % share["code"],
                 "  Or open: %s" % sh_link,
                 "  This server's fingerprint: %s (check it matches when you add it)" % share["fingerprint"],
                 "  In your own MOXMUS: Sharing > Add a shared server.", ""]
    if kind != "server":
        text += ["IF YOU DON'T HAVE A SERVER" if kind == "both" else "ACCEPT THE INVITE",
                 "You'll be able to %s: %s." % (role_txt, lib_txt),
                 "Create your login: %s" % link, ""]
    text += ["This %s expires on %s. %s" % ("invite" if kind != "server" else "code", exp,
                                            "Use one of the two; using one turns the other off." if kind == "both" else
                                            ("The link works once." if kind != "server" else "The code works once.")), "",
             "--",
             "You got this because %s entered your address. If you weren't expecting it, you can ignore this email; "
             "nothing happens unless you use the link or code." % who]
    e = _html.escape
    note_html = ""
    if note:
        note_html = ('<tr><td style="padding:0 32px 18px"><div style="border-left:3px solid #8424EA;background:#1d1530;'
                     'padding:12px 16px;border-radius:8px;color:#e9e3f5;font-size:15px;line-height:1.5;white-space:pre-wrap">'
                     '%s</div></td></tr>' % e(note))
    logo = base_url.rstrip("/") + "/static/logo-full.png"
    blocks = ""
    if share:
        blocks += """<tr><td style="padding:0 32px 6px;color:#e9e3f5;font-size:14px;font-weight:600">%(h)s</td></tr>
<tr><td style="padding:0 32px 10px;color:#bfb4d6;font-size:14px;line-height:1.5">Add <b style="color:#e9e3f5">%(libs)s</b> to your server. You don't need an account on theirs.</td></tr>
<tr><td align="center" style="padding:0 32px 10px"><div style="display:inline-block;background:#0d0a14;border:1px solid #2a2140;border-radius:10px;padding:12px 22px;color:#f3eefc;font-size:24px;letter-spacing:3px;font-family:Consolas,Menlo,monospace">%(code)s</div></td></tr>
<tr><td align="center" style="padding:0 32px 10px"><a href="%(shlink)s" style="display:inline-block;background:#8424EA;color:#ffffff;text-decoration:none;font-weight:600;font-size:16px;padding:13px 28px;border-radius:10px">Add to my server</a></td></tr>
<tr><td style="padding:0 32px 18px;color:#8f84a8;font-size:12px;line-height:1.5">This server's fingerprint is <span style="font-family:Consolas,Menlo,monospace;color:#bfb4d6">%(fp)s</span>. Check that it matches when you add it. In your own MOXMUS: Sharing, then Add a shared server.</td></tr>
""" % {"h": e("If you run your own MOXMUS server" if kind == "both" else "Add it to your server"), "libs": e(lib_txt),
       "code": e(share["code"]), "shlink": e(sh_link), "fp": e(share["fingerprint"])}
    if kind != "server":
        blocks += """<tr><td style="padding:0 32px 6px;color:#e9e3f5;font-size:14px;font-weight:600">%(h)s</td></tr>
<tr><td style="padding:0 32px 14px;color:#bfb4d6;font-size:14px;line-height:1.5">You'll be able to %(role)s: <b style="color:#e9e3f5">%(libs)s</b>.</td></tr>
<tr><td align="center" style="padding:0 32px 18px"><a href="%(link)s" style="display:inline-block;background:%(bg)s;color:#ffffff;text-decoration:none;font-weight:600;font-size:16px;padding:13px 28px;border-radius:10px">%(btn)s</a></td></tr>
<tr><td style="padding:0 32px 8px;color:#8f84a8;font-size:12px;line-height:1.5;word-break:break-all">Or open this link: <a href="%(link)s" style="color:#B07CFF">%(link)s</a></td></tr>
""" % {"h": e("If you don't have a server" if kind == "both" else "Accept the invite"), "role": e(role_txt),
       "libs": e(lib_txt), "link": e(link), "bg": "#3a2a5c" if kind == "both" else "#8424EA",
       "btn": "Create my login" if kind == "both" else "Accept invite"}
    title = ("%s shared their library with you" if kind == "server" else "%s invited you to %s") % ((e(who),) if kind == "server" else (e(who), e(server_name())))
    html = """<!doctype html><html><body style="margin:0;padding:0;background:#0d0a14">
<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" style="background:#0d0a14;padding:24px 0"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%%;background:#151020;border:1px solid #2a2140;border-radius:16px;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<tr><td align="center" style="padding:28px 32px 8px"><img src="%(logo)s" width="180" alt="MOXMUS" style="display:block;border:0;max-width:180px;height:auto;color:#B07CFF;font-size:24px;font-weight:700"></td></tr>
<tr><td style="padding:8px 32px 6px;color:#f3eefc;font-size:20px;font-weight:600">%(title)s</td></tr>
<tr><td style="padding:0 32px 18px;color:#bfb4d6;font-size:15px;line-height:1.5">Movies and shows on <span style="color:#B07CFF">%(host)s</span>.</td></tr>
%(note)s
%(blocks)s
<tr><td style="padding:0 32px 22px;color:#8f84a8;font-size:12px">This %(what)s expires on %(exp)s.%(both)s</td></tr>
<tr><td style="padding:16px 32px 26px;border-top:1px solid #2a2140;color:#6f6688;font-size:11px;line-height:1.5">You got this because %(who)s entered your address. If you weren't expecting it, you can ignore this email; nothing happens unless you use the link or code.</td></tr>
</table></td></tr></table></body></html>""" % {"logo": e(logo), "who": e(who), "title": title, "host": e(host), "note": note_html,
                                                 "blocks": blocks, "exp": e(exp), "what": "code" if kind == "server" else "invite",
                                                 "both": " Use one of the two; using one turns the other off." if kind == "both" else ""}
    return subject, "\n".join(text) + "\n", html


def deliver(admin, iid, tok, base_url, share=None):
    """Email the invite (SMTP / Gmail app password by default, or Connect Gmail when chosen under Advanced).
    Returns {"sent": bool, "via", "error", "link"}; without email set up, or on any failure, the link (and the share
    code) is returned so the admin can pass it on (copy / QR)."""
    from . import mailer
    inv = db.row("SELECT * FROM invites WHERE id=?", (iid,))
    link = link_for(base_url, tok)
    extra = {}
    if share:
        extra = {"share": {"code": share["code"], "link": share["link"], "fingerprint": share["fingerprint"],
                           "expires_at": share["expires_at"], "id": share["id"]}}
    if inv.get("kind") == "server" and share:
        link = share["link"]
    how = mailer.active(admin)
    snd = mailer.sender(admin)
    if not how:
        with db.tx() as c:
            c.execute("UPDATE invites SET sent_via='link' WHERE id=?", (iid,))
        return {"sent": False, "via": "link", "error": None, "link": link, "mail": snd["status"], "method": snd["method"], **extra}
    name = snd.get("from_name") or admin.get("username")
    subject, text, html = compose(inv, link_for(base_url, tok), name, base_url, share)
    try:
        if how == "gmail_oauth":
            gmail.send(admin["id"], inv["email"], subject, text, html, msgid_domain=urlparse(base_url).hostname)
        else:
            mailer.send(inv["email"], subject, text, html, from_name=name, msgid_domain=urlparse(base_url).hostname)
    except (gmail.GmailError, mailer.MailError) as e:
        with db.tx() as c:
            c.execute("UPDATE invites SET send_error=?, sent_via='link' WHERE id=?", (e.message[:300], iid))
        useractivity.record("invite_send_failed", user=admin, detail={"email": inv["email"], "reason": e.code, "via": how})
        if e.reconnect:
            useractivity.record("gmail_error" if how == "gmail_oauth" else "email_error", user=admin, detail={"reason": e.code})
        return {"sent": False, "via": "link", "error": e.message, "reconnect": e.reconnect, "link": link, "method": how, **extra}
    with db.tx() as c:
        c.execute("UPDATE invites SET sent_at=?, sent_via=?, send_error=NULL, send_count=send_count+1 WHERE id=?",
                  (int(time.time()), "gmail" if how == "gmail_oauth" else "email", iid))
    useractivity.record("invite_sent", user=admin, detail={"email": inv["email"], "via": how, "from": snd.get("from_addr"),
                                                           "kind": inv.get("kind") or "account"})
    return {"sent": True, "via": how, "from": snd.get("from_addr"), "from_name": name, "link": link, **extra}
