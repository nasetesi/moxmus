"""2.7.0: server sharing by code (Invite a server) + password reset. Schema 16.

    PYTHONPATH=<site with fastapi/uvicorn> python3 tests/test_v270.py

Made-up logins and example.com addresses only. Server A runs in this process, server B in a subprocess; both are
bound to 127.0.0.1 and send no mail except to a fake SMTP server in this process.
"""
import base64
import hashlib
import http.server
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
TMP = tempfile.mkdtemp(prefix="ms-v270-")
DATA = TMP + "/data-a"
os.environ["MS_DATA_DIR"] = DATA
os.environ["MS_SESSION_DAYS"] = "30"

import mock_smtp  # noqa: E402
SMTP = mock_smtp.start("starttls")
os.environ["MS_GMAIL_SMTP_HOST"] = "localhost"
os.environ["MS_GMAIL_SMTP_PORT"] = str(SMTP.port)
os.environ["MS_SMTP_CAFILE"] = mock_smtp.CAFILE
os.environ["MS_MAIL_BACKOFF_SCALE"] = "0.001"

from app import auth, db, fed, keys, pwreset, server, settings, transcode, useractivity, invites  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def section(t):
    print(t, flush=True)


PW_ADMIN, PW_VIEW = "TestPass14!", "TestView14!"
PUBLIC_A = "https://media.example.com"

# ---------------------------------------------------------------- server A (this process)
db.migrate()
keys.ensure()
auth.create_user("admin", PW_ADMIN, is_admin=True)
auth.create_user("viewer", PW_VIEW, is_admin=False, email="viewer@example.com")
auth.create_user("noemail", "NoMailPass14!", is_admin=False)
settings.put("server_name", "North")
now = int(time.time())
media = Path(DATA) / "media"
media.mkdir(parents=True, exist_ok=True)
clip = media / "heat.mp4"
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "8", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-movflags", "+faststart", str(clip)], check=True)
with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)",
              ("Movies", "movies", str(media), 0, now))
    lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed) "
              "VALUES(?,?, 'video','movie',?,?,?,8,?,0)", (lid, str(clip), "Heat", "Heat", 1995, now))
    iid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
try:
    from app import scanner
    for fn in ("probe_item", "probe_pending", "probe_all"):
        if hasattr(scanner, fn):
            try:
                getattr(scanner, fn)(iid) if fn == "probe_item" else getattr(scanner, fn)()
            except Exception:
                pass
            break
except Exception:
    pass
try:
    db.get().close()
    db._local.conn = None
except Exception:
    pass

import uvicorn  # noqa: E402

def _free_port():
    import socket
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


PORT_A = _free_port()
PORT_B = _free_port()
BASE_A = "http://127.0.0.1:%d" % PORT_A
BASE_B = "http://127.0.0.1:%d" % PORT_B
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT_A, log_level="warning"), daemon=True).start()

DATA_B = TMP + "/data-b"
Path(DATA_B).mkdir()
child_b = r"""
import os, sys
os.environ["MS_DATA_DIR"] = %r
os.environ["MS_SESSION_DAYS"] = "30"
sys.path.insert(0, %r)
from app import auth, db, keys, server, settings
db.migrate()
keys.ensure()
auth.create_user("admin", "TestPass14!", is_admin=True)
auth.create_user("bob", "BobPass14!!", is_admin=False)
auth.create_user("carol", "CarolPass14!", is_admin=False)
auth.create_user("dave", "DavePass14!!", is_admin=False)
settings.put("server_name", "Harbor")
import uvicorn
uvicorn.run(server.app, host="127.0.0.1", port=%d, log_level="warning")
""" % (DATA_B, str(ROOT), PORT_B)
proc_b = subprocess.Popen([sys.executable, "-c", child_b], cwd=str(ROOT), stdout=open(TMP + "/b.log", "w"), stderr=subprocess.STDOUT)


def wait_up(url, tries=100):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=0.3).read()
            return True
        except Exception:
            time.sleep(0.1)
    return False


def req(base, path, method="GET", data=None, cookies=None, headers=None, raw=False):
    h = {"Accept": "application/json"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(base + path, data=body, method=method, headers=h)
    cj = cookies if cookies is not None else CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    try:
        with opener.open(r, timeout=30) as resp:
            b = resp.read()
            hh = {k.title(): v for k, v in resp.headers.items()}
            if raw:
                return resp.status, b, cj, hh
            try:
                return resp.status, json.loads(b.decode()), cj, hh
            except Exception:
                return resp.status, b.decode(errors="replace"), cj, hh
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b.decode()), cj, {k.title(): v for k, v in e.headers.items()}
        except Exception:
            return e.code, b.decode(errors="replace"), cj, {k.title(): v for k, v in e.headers.items()}


def detail(body):
    d = body.get("detail") if isinstance(body, dict) else body
    return d if isinstance(d, str) else json.dumps(d)


def login(base, user, pw):
    cj = CookieJar()
    st, body, cj, _ = req(base, "/api/login", "POST", {"username": user, "password": pw}, cookies=cj)
    return cj if st == 200 else None


def mails(to=None):
    return [m for m in SMTP.received if (to is None or to in m["to"] if isinstance(m["to"], str) else to in str(m["to"]))]


def mail_text(m):
    import email
    from email import policy
    msg = email.message_from_string(m["data"] if isinstance(m["data"], str) else m["data"].decode("utf-8", "replace"), policy=policy.default)
    part = msg.get_body(preferencelist=("plain",))
    return (part.get_content() if part else msg.get_content()), msg


check(wait_up(BASE_A), "server A started")
check(wait_up(BASE_B), "server B started")

# ================================================================ version, schema, docs
section("version, schema and migration 15 -> 16")
check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 0), "version is 2.7.0 or later (%s)" % __version__)
src_db = (ROOT / "app/db.py").read_text()
check("SCHEMA_VERSION = 16" in src_db and "_backup_db(c, 16)" in src_db, "SCHEMA_VERSION is 16 and migrate snapshots pre-schema16")
v = db.row("SELECT value FROM meta WHERE key='schema_version'")
check(v and v["value"] == "16", "fresh database is schema 16")
for t in ("password_resets", "peer_streams"):
    check(db.row("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (t,)), "table %s exists" % t)
src_server = (ROOT / "app/server.py").read_text()
check(len(re.findall(r"^def _base_url\(", src_server, re.M)) == 1, "only one _base_url() (the public-address one)")

old = Path(TMP) / "old"
old.mkdir()
ar = subprocess.run("git -C %s archive 3b19bfd | tar -x -C %s" % (ROOT, old), shell=True, capture_output=True, text=True)
side = Path(TMP) / "pre15"
side.mkdir()
if ar.returncode == 0:
    sub = subprocess.run([sys.executable, "-c", "import os,sys; os.environ['MS_DATA_DIR']=%r; sys.path.insert(0,%r); from app import db, auth; db.migrate(); "
                          "auth.create_user('olduser','OldPass14!!',is_admin=True,email='old@example.com')" % (str(side), str(old))],
                         cwd=str(old), capture_output=True, text=True)
    cn = sqlite3.connect(str(side / "media-server.db"))
    ver = cn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    cn.close()
    check(sub.returncode == 0 and ver and ver[0] == "15", "planted a real schema-15 database from 2.6.10 (%s %s)" % (ver, sub.stderr[-200:]))
    child = r"""
import os, sys
os.environ["MS_DATA_DIR"] = %r
sys.path.insert(0, %r)
from app import db
db.migrate()
db.migrate()
c = db.get()
print("VER", c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])
print("USER", c.execute("SELECT username, email FROM users").fetchone()[0])
cols = lambda t: [r[1] for r in c.execute("PRAGMA table_info(%%s)" %% t)]
print("COLS", "kind" in cols("invites"), "hash_v" in cols("share_codes"), "ticket_epoch" in cols("peers"), "password_changed_at" in cols("users"), "max_streams_per_user" in cols("peer_grants"))
print("TABLES", bool(c.execute("select 1 from sqlite_master where name='password_resets'").fetchone()), bool(c.execute("select 1 from sqlite_master where name='peer_streams'").fetchone()))
""" % (str(side), str(ROOT))
    r = subprocess.run([sys.executable, "-c", child], cwd=str(ROOT), capture_output=True, text=True)
    check("VER 16" in r.stdout and "USER olduser" in r.stdout, "migrate() takes the 2.6.10 database to 16 and keeps users (%s)" % (r.stdout + r.stderr)[-300:])
    check("COLS True True True True True" in r.stdout and "TABLES True True" in r.stdout, "new columns and tables are there after the upgrade (and running it twice is fine)")
    check((side / "media-server.db.pre-schema16").is_file(), "pre-schema16 snapshot was written")
else:
    # The public repository has no 2.6.10 commit to export; the 15 -> 16 migration test needs a real 2.6.10 tree.
    print("  (skipped: the 15 -> 16 migration test needs the 2.6.10 source tree: %s)" % ar.stderr.strip().splitlines()[0][:100])

# ================================================================ forgot password
section("forgot password: no mail set up -> ask your admin")
ca = login(BASE_A, "admin", PW_ADMIN)
check(ca is not None, "admin signs in on A")
st, ss, _, _ = req(BASE_A, "/api/setup-status")
check(st == 200 and ss.get("mail_configured") is False and ss.get("password_reset") == "ask_admin", "setup-status says ask_admin (%s)" % ss)
st, r, _, _ = req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"})
check(st == 200 and r.get("ok") and "email address on file" in r.get("message", ""), "request gives the generic answer")
check(len(SMTP.received) == 0, "no mail without SMTP")
st, r_missing, _, _ = req(BASE_A, "/api/password-reset", "POST", {"username": "nobody-here"})
check(r_missing == r, "unknown account gets the byte-identical answer")

section("forgot password: with email set up")
st, es = req(BASE_A, "/api/settings/smtp", "PUT", {"provider": "gmail", "user": mock_smtp.USER, "password": mock_smtp.PASSWORD, "from_name": "North Host"},
             cookies=ca)[:2]
check(st == 200, "SMTP saved on A (%s)" % st)
st, ss, _, _ = req(BASE_A, "/api/setup-status")
check(ss.get("mail_configured") is True and ss.get("password_reset") == "mail", "setup-status says mail")
pwreset.reset_limits()
t0 = time.time()
n0 = len(SMTP.received)
st, r1, _, _ = req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"}, headers={"Host": "evil.example.net"})
check(st == 200 and len(SMTP.received) == n0, "without a Public address the server sends no link (never builds one from a Host header)")
settings.put("public_url", PUBLIC_A)
n0 = len(SMTP.received)
st, r1, _, _ = req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"}, headers={"Host": "evil.example.net"})
dt = time.time() - t0
check(st == 200 and len(SMTP.received) == n0 + 1, "a reset email went out")
body, msg = mail_text(SMTP.received[-1])
check(msg["To"] and "viewer@example.com" in msg["To"], "to the address on file")
m = re.search(r"(https://media\.example\.com/#/reset/[A-Za-z0-9_-]+)", body)
mc = re.search(r"\b([A-Z2-9]{4}-[A-Z2-9]{4})\b", body)
check(bool(m) and bool(mc), "the email has the link and an 8-character code")
check("evil.example.net" not in body and "evil.example.net" not in str(msg), "link uses the Public address, not the spoofed Host")
tok1 = m.group(1).rsplit("/", 1)[1]
code1 = mc.group(1)
st, r2, _, _ = req(BASE_A, "/api/password-reset", "POST", {"username": "noemail"})
check(st == 200 and r2 == r1 and len(SMTP.received) == n0 + 1, "an account with no email: same answer, nothing sent")
st, r3, _, _ = req(BASE_A, "/api/password-reset", "POST", {"username": "VIEWER@example.com"})
check(st == 200 and len(SMTP.received) == n0 + 2, "email address (any case) also finds the account")
body2, _ = mail_text(SMTP.received[-1])
m2 = re.search(r"#/reset/([A-Za-z0-9_-]+)", body2)
code2 = re.search(r"\b([A-Z2-9]{4}-[A-Z2-9]{4})\b", body2).group(1)
check(m2.group(1) != tok1, "a second request makes a new link")
st, p, _, _ = req(BASE_A, "/api/password-reset/%s" % tok1)
check(st == 400, "the first link stopped working when a newer one was issued")
raw_db = Path(DATA, "media-server.db").read_bytes()
check(tok1.encode() not in raw_db and code1.replace("-", "").encode() not in raw_db and code2.replace("-", "").encode() not in raw_db,
      "tokens and codes are stored hashed only")

section("redeem by the TV code")
cv1 = login(BASE_A, "viewer", PW_VIEW)
cv2 = login(BASE_A, "viewer", PW_VIEW)
check(cv1 and cv2, "viewer has two signed-in devices")
st, p, _, _ = req(BASE_A, "/api/password-reset/%s" % code2.lower())
check(st == 200 and p.get("username", "").startswith("v") and "iewe" not in p.get("username"), "preview by code shows a masked name (%s)" % p.get("username"))
st, r, cjn, _ = req(BASE_A, "/api/password-reset/%s/confirm" % code2, "POST", {"new_password": "short"})
check(st == 400, "short password refused")
NEWPW = "BrandNewPass9!"
st, r, cjn, _ = req(BASE_A, "/api/password-reset/%s/confirm" % code2, "POST", {"new_password": NEWPW})
check(st == 200 and r.get("token") and r.get("username") == "viewer", "reset confirmed; the app gets a session token")
check(req(BASE_A, "/api/me", cookies=cjn)[0] == 200, "this device is signed in (cookie)")
check(req(BASE_A, "/api/me", cookies=cv1)[0] == 401 and req(BASE_A, "/api/me", cookies=cv2)[0] == 401, "every other device was signed out")
check(login(BASE_A, "viewer", PW_VIEW) is None and login(BASE_A, "viewer", NEWPW) is not None, "old password stops, new one works")
st, _, _, _ = req(BASE_A, "/api/password-reset/%s/confirm" % code2, "POST", {"new_password": "AnotherOne99!"})
check(st == 400, "a code works once")

section("expiry and rate limits")
pwreset.reset_limits()
req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"})
body3, _ = mail_text(SMTP.received[-1])
tok3 = re.search(r"#/reset/([A-Za-z0-9_-]+)", body3).group(1)
with db.tx() as c:
    c.execute("UPDATE password_resets SET expires_at=? WHERE used_at IS NULL", (int(time.time()) - 5,))
check(req(BASE_A, "/api/password-reset/%s" % tok3)[0] == 400, "an expired link is refused")
pwreset.reset_limits()
codes = []
for i in range(12):
    codes.append(req(BASE_A, "/api/password-reset/ZZZZ-%04d" % (1000 + i))[0])
check(codes[:10] == [400] * 10 and codes[10] == 429, "wrong codes: 10 tries then 429 (%s)" % codes)
pwreset.reset_limits()
sts = [req(BASE_A, "/api/password-reset", "POST", {"username": "nobody%d" % i})[0] for i in range(7)]
check(sts[:5] == [200] * 5 and sts[5] == 429, "reset requests are limited per address (%s)" % sts)
pwreset.reset_limits()
req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"})
req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"})
req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"})
n = len(SMTP.received)
req(BASE_A, "/api/password-reset", "POST", {"username": "viewer"})
check(len(SMTP.received) == n, "a fourth request for the same account in an hour sends nothing")
pwreset.reset_limits()
settings.put("public_url", PUBLIC_A)

section("admin reset: temporary password, link")
viewer = db.row("SELECT * FROM users WHERE username='viewer'")
cvw = login(BASE_A, "viewer", NEWPW)
st, r, _, _ = req(BASE_A, "/api/users/%d/password" % viewer["id"], "POST", {"generate": True}, cookies=ca)
tmp_pw = r.get("temporary_password") if isinstance(r, dict) else None
check(st == 200 and tmp_pw and len(tmp_pw) >= 12, "admin gets a one-time temporary password (%s)" % st)
check(req(BASE_A, "/api/me", cookies=cvw)[0] == 401, "viewer's existing sessions ended")
ct = login(BASE_A, "viewer", tmp_pw)
st, me, _, _ = req(BASE_A, "/api/me", cookies=ct)
check(st == 200 and me.get("must_change_pw"), "temp password signs in and flags must_change_pw")
st, r, _, _ = req(BASE_A, "/api/libraries", cookies=ct)
check(st == 403 and isinstance(r, dict) and r.get("code") == "must_change_pw", "server refuses everything else until a new password is chosen")
st, r, _, _ = req(BASE_A, "/api/me/password", "POST", {"current_password": "wrong", "new_password": "ChosenPass77!"}, cookies=ct)
check(st == 400, "change needs the current (temporary) password")
st, r, ct2, _ = req(BASE_A, "/api/me/password", "POST", {"current_password": tmp_pw, "new_password": "ChosenPass77!"}, cookies=ct)
check(st == 200 and r.get("token"), "viewer picks a new password")
check(req(BASE_A, "/api/libraries", cookies=ct2)[0] == 200, "then everything works")
check(login(BASE_A, "viewer", tmp_pw) is None, "the temporary password is dead")

st, r, _, _ = req(BASE_A, "/api/users/%d/password-reset" % viewer["id"], "POST", {"send": False}, cookies=ca)
check(st == 200 and r.get("link", "").startswith(PUBLIC_A + "/#/reset/") and r.get("code") and not r.get("sent"), "admin link + code without sending")
n = len(SMTP.received)
st, r2, _, _ = req(BASE_A, "/api/users/%d/password-reset" % viewer["id"], "POST", {"send": True}, cookies=ca)
check(st == 200 and r2.get("sent") and len(SMTP.received) == n + 1, "admin can email the link")
check(req(BASE_A, "/api/users/%d/password-reset" % viewer["id"], "POST", {"send": False}, cookies=ct2)[0] == 403, "non-admin cannot make reset links")
st, ex, _, _ = req(BASE_A, "/api/password-reset/%s" % r2["code"])
check(st == 200 and abs(ex["expires_at"] - time.time() - 86400) < 120, "admin reset lasts 24 hours")

section("change own password, sign out others; own email")
cs1 = login(BASE_A, "viewer", "ChosenPass77!")
cs2 = login(BASE_A, "viewer", "ChosenPass77!")
st, r, cs1b, _ = req(BASE_A, "/api/me/password", "POST", {"current_password": "ChosenPass77!", "new_password": "ChosenPass88!", "sign_out_others": False}, cookies=cs1)
check(st == 200 and req(BASE_A, "/api/me", cookies=cs2)[0] == 200 and req(BASE_A, "/api/me", cookies=cs1b)[0] == 200, "unticked: other devices stay signed in")
st, r, cs1c, _ = req(BASE_A, "/api/me/password", "POST", {"current_password": "ChosenPass88!", "new_password": "ChosenPass99!"}, cookies=cs1b)
check(st == 200 and req(BASE_A, "/api/me", cookies=cs2)[0] == 401 and req(BASE_A, "/api/me", cookies=cs1c)[0] == 200, "default: other devices signed out, this one kept")
st, r, _, _ = req(BASE_A, "/api/me/email", "PUT", {"email": "new@example.com", "current_password": "bad"}, cookies=cs1c)
check(st == 400, "changing email needs the current password")
st, r, _, _ = req(BASE_A, "/api/me/email", "PUT", {"email": "new@example.com", "current_password": "ChosenPass99!"}, cookies=cs1c)
check(st == 200 and db.row("SELECT email FROM users WHERE username='viewer'")["email"] == "new@example.com", "own email saved")
st, r, _, _ = req(BASE_A, "/api/me/email", "PUT", {"email": "admin-mail@example.com", "current_password": PW_ADMIN}, cookies=ca)
check(st == 200, "admin can add their own email")

section("activity never holds secrets")
useractivity.flush()
blob = json.dumps(db.rows("SELECT * FROM activity"))
secrets_seen = [tok1, tok3, code1, code1.replace("-", ""), code2, code2.replace("-", ""), tmp_pw, NEWPW, "ChosenPass77!", r2.get("code") or "-", r2.get("link") or "-"]
check(not any(s in blob for s in secrets_seen), "no token, code or password appears in Activity")
check("password_reset_requested" in blob and "password_reset_completed" in blob and "password_reset" in blob, "reset events are recorded")
useractivity.record("share_stop", actor={"id": 1, "username": "oops"}, detail="x")
check(useractivity.flush() >= 1, "a dict passed as actor no longer wedges the activity writer")

# ================================================================ invites with a share code
section("invites: kind both / server / account")
cb = login(BASE_B, "admin", "TestPass14!")
check(cb is not None, "B admin signs in")
cv = login(BASE_A, "viewer", "ChosenPass99!")
n = len(SMTP.received)
st, inv_acct, _, _ = req(BASE_A, "/api/invites", "POST", {"email": "friend1@example.com", "kind": "account"}, cookies=ca)
check(st == 200 and inv_acct.get("sent") and "share" not in inv_acct, "account-only invite works as before (no code)")
t_acct, _ = mail_text(SMTP.received[-1])
check("Code:" not in t_acct and "/#/invite/" in t_acct, "account-only email has just the account link")
st, inv_both, _, _ = req(BASE_A, "/api/invites", "POST", {"email": "host@example.com", "kind": "both", "all_libraries": True,
                                                         "note": "Try the new films"}, cookies=ca)
check(st == 200 and inv_both.get("sent") and (inv_both.get("share") or {}).get("code"), "combined invite sent with a share code (%s)" % detail(inv_both)[:200])
t_both, msg_both = mail_text(SMTP.received[-1])
sc = re.search(r"Code: ([A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4})", t_both)
check(bool(sc) and PUBLIC_A + "/#/share/" in t_both and PUBLIC_A + "/#/invite/" in t_both and keys.fingerprint() in t_both,
      "one email: code, share button link, fingerprint and the account link")
html_part = msg_both.get_body(preferencelist=("html",))
check(html_part is not None and "Add to my server" in html_part.get_content() and "Create my login" in html_part.get_content(), "HTML email has both buttons")
check("evil" not in t_both, "links use the Public address")
code_both = sc.group(1)
acct_tok_both = re.search(r"/#/invite/([A-Za-z0-9_-]+)", t_both).group(1)
st, il, _, _ = req(BASE_A, "/api/invites", cookies=ca)
row = next(i for i in il["invites"] if i["id"] == inv_both["id"])
check(row["kind"] == "both" and row["share_state"] == "pending" and row["state"] == "pending", "invite list shows kind and share state")
st, inv_srv, _, _ = req(BASE_A, "/api/invites", "POST", {"email": "viewer@example.com", "kind": "server", "send": False}, cookies=ca)
check(st == 200 and inv_srv.get("share", {}).get("code") and "/#/share/" in inv_srv.get("link", ""), "server-only invite for an existing user's email is allowed")
st, inv_dup, _, _ = req(BASE_A, "/api/invites", "POST", {"email": "new@example.com", "kind": "both"}, cookies=ca)
check(st == 409, "account paths still refuse an email that has an account")
srv_tok = None
st, p, _, _ = req(BASE_A, "/api/invite/%s" % "x" * 20)
check(st == 404, "unknown account link 404")
row_srv = db.row("SELECT * FROM invites WHERE id=?", (inv_srv["id"],))
check(row_srv["kind"] == "server", "server-only invite stored with kind=server")
check(req(BASE_A, "/api/invites", "POST", {"email": "a@example.com", "kind": "both"}, cookies=cv)[0] == 403, "only admins can invite")

section("hashed codes")
raw_db = Path(DATA, "media-server.db").read_bytes()
check(code_both.replace("-", "").encode() not in raw_db, "share code is not stored in clear")
rows = db.rows("SELECT code_hash, hash_v FROM share_codes")
check(all(r["hash_v"] == 2 for r in rows) and all(r["code_hash"] != fed.code_hash(code_both, 1) for r in rows), "new codes use the keyed hash (v2)")
check(fed.code_hash("abcd-efgh-jklm") == fed.code_hash("ABCDEFGHJKLM"), "codes ignore case and dashes")

section("redeeming: hello, identity checks, fingerprint")
st, h0, _, _ = req(BASE_A, "/api/fed/hello")
check(st == 200 and h0.get("fingerprint") == keys.fingerprint() and h0.get("proto") == 2 and "offered" not in h0, "plain hello: identity, protocol 2, no offer")
st, h1, _, _ = req(BASE_A, "/api/fed/hello?c=%s" % code_both)
check(st == 200 and any(o["name"] == "Movies" for o in h1.get("offered", [])) and h1.get("shared_by"), "hello with a code lists what is offered and who shares")
st, prev, _, _ = req(BASE_B, "/api/sharing/accept", "POST", {"url": BASE_A, "code": code_both, "expect_fp": "MOVI-AAAA-BBBB-CCCC"}, cookies=cb)
check(st == 200 and prev.get("preview") and prev.get("fingerprint_match") is False, "preview flags a fingerprint that does not match the invite")
st, bad, _, _ = req(BASE_B, "/api/sharing/accept", "POST", {"url": BASE_A, "code": code_both, "expect_fp": "MOVI-AAAA-BBBB-CCCC", "confirm": True, "my_url": BASE_B}, cookies=cb)
check(st == 400 and "fingerprint" in detail(bad).lower(), "confirm is refused when the fingerprint differs")
check(db.row("SELECT COUNT(*) n FROM peers")["n"] == 0, "nothing was paired after the refusal")
st, bad, _, _ = req(BASE_B, "/api/sharing/accept", "POST", {"link": "http://127.0.0.1:%d/#/share/%s" % (PORT_A, code_both), "confirm": True}, cookies=cb)
check(st == 400, "a server address that came from a link must be public HTTPS (%s)" % detail(bad)[:80])

# a fake "server" that lies about its identity
class Liar(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        out = dict(h0)
        out["server_id"] = "AAAAAAAAAAAAAAAAAAAA"
        b = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


liar = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Liar)
threading.Thread(target=liar.serve_forever, daemon=True).start()
st, bad, _, _ = req(BASE_B, "/api/sharing/accept", "POST", {"url": "http://127.0.0.1:%d" % liar.server_port, "code": "ABCDEFGHJKLM"}, cookies=cb)
check(st == 502 and "identity" in detail(bad).lower(), "a server whose identity does not match its key is refused (%s)" % st)
liar.shutdown()

section("redeeming: accept")
st, acc, _, _ = req(BASE_B, "/api/sharing/accept", "POST", {"url": BASE_A, "code": code_both, "confirm": True, "my_url": BASE_B,
                                                            "expect_fp": keys.fingerprint(), "expose_names": True}, cookies=cb)
check(st == 200 and acc.get("ok"), "B adds A with the emailed code (%s)" % detail(acc)[:200])
useractivity.flush()
act = [r for r in db.rows("SELECT * FROM activity WHERE kind IN ('share_pair','share_accept')")]
check(any(r["kind"] == "share_pair" for r in act), "A's Activity notes the connection")
st, il, _, _ = req(BASE_A, "/api/invites", cookies=ca)
row = next(i for i in il["invites"] if i["id"] == inv_both["id"])
check(row["state"] == "accepted" and row["accepted_via"] == "server" and row["accepted_peer"] == "Harbor", "the invite is marked accepted by a server (Harbor)")
check(req(BASE_A, "/api/invite/%s" % acct_tok_both)[0] == 404, "the account link of that invite is retired")
st, again, _, _ = req(BASE_B, "/api/sharing/accept", "POST", {"url": BASE_A, "code": code_both, "confirm": True, "my_url": BASE_B}, cookies=cb)
check(st in (400, 401, 403, 404, 409), "the code works once (%s)" % st)

section("catalog, names and limits on B")
st, libs, _, _ = req(BASE_B, "/api/libraries", cookies=cb)
rem = [l for l in libs if (l.get("id") or 0) < 0]
check(st == 200 and len(rem) == 1, "B lists the shared library")
rl = rem[0]
check(rl.get("peer_name") == "North" and rl.get("display_name") == "Movies (North)" and rl.get("group") == "North" and rl.get("state") == "ok",
      "display_name / group / state for apps without grouping (%s)" % {k: rl.get(k) for k in ("peer_name", "display_name", "group", "state")})
check(rl.get("shared_by") in ("admin",), "B shows who shared it (%s)" % rl.get("shared_by"))
st, its, _, _ = req(BASE_B, "/api/libraries/%s/items" % rl["id"], cookies=cb)
heat = next(i for i in its["items"] if i["title"] == "Heat")
st, sh, _, _ = req(BASE_B, "/api/sharing", cookies=cb)
peer = sh["peers"][0]
g = fed.list_peers()[0]["grants"][0]
check(g["max_quality"] == "1080p" and g["max_streams"] == 2 and g["max_streams_per_user"] == 1 and not g.get("can_download"),
      "defaults: 1080p, 2 streams, 1 per person, no downloads (%s)" % g)
check(peer["remote_state"] == "ok" and peer["expose_names"] is True, "peer shows state and name sharing")

# ---------------------------------------------------------------- playing
section("playing from the sharer's server")
cbob = login(BASE_B, "bob", "BobPass14!!")
ccarol = login(BASE_B, "carol", "CarolPass14!")
cdave = login(BASE_B, "dave", "DavePass14!!")
st, _, _, _ = req(BASE_B, "/api/sharing/remote/%s/visible" % rl["id"], "PUT", {"users": None}, cookies=cb)


def play(cj, profile="1080p"):
    return req(BASE_B, "/api/sharing/play", "POST", {"item_id": heat["id"], "profile": profile}, cookies=cj)


st, p1, _, _ = play(cbob)
check(st == 200 and p1.get("src"), "bob starts a stream (%s %s)" % (st, detail(p1)[:150]))
url1 = p1.get("src", "")
ticket1 = p1["ticket"]
check(url1.startswith("http://127.0.0.1:%d/api/fed/play/" % PORT_A) or url1.startswith("/api/sharing/proxy/"),
      "playback goes to A (direct, or through B's proxy for a non-LAN http address)")
st, plb, _, _ = req(BASE_B, url1, cookies=cbob, raw=True) if url1.startswith("/") else (200, b"#EXTM3U", None, None)
check(st == 200 and b"#EXTM3U" in plb, "B's proxy path serves the playlist when used")
st, pl, _, hd = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ticket1, raw=True)
check(st == 200 and b"#EXTM3U" in pl, "A serves the playlist (%s)" % st)
check(hd.get("Access-Control-Allow-Origin") == "*" and not hd.get("Access-Control-Allow-Credentials"), "CORS: any origin, no credentials")
st, _, _, hd = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ticket1, "OPTIONS", headers={"Origin": "https://app.example.org", "Access-Control-Request-Method": "GET"})
check(st in (200, 204) and hd.get("Access-Control-Allow-Origin") == "*", "CORS preflight answers")
fed._tickets.clear()
st, pl, _, _ = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ticket1, raw=True)
check(st == 200, "a ticket survives a server restart (stateless, memory cleared)")
st, _, _, _ = req(BASE_A, "/api/fed/play/%s/index.m3u8" % (ticket1[:-3] + "AAA"))
check(st == 403, "a forged ticket is refused")
useractivity.flush()
pa = db.rows("SELECT * FROM activity WHERE kind='share_play'")
check(len(pa) >= 1 and "bob" in (pa[-1]["actor"] or "") and "Harbor" in (pa[-1]["actor"] or ""), "remote play shows in A's Activity by name (%s)" % (pa[-1]["actor"] if pa else None))
check(ticket1 not in json.dumps(pa), "tickets are not logged in Activity")

st, p1b, _, _ = play(cbob)
check(st == 200, "bob presses Back and plays again: no lock-out")
st, _, _, _ = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ticket1)
check(st == 403, "bob's older stream was replaced (1 per person)")
st, p2, _, _ = play(ccarol)
check(st == 200, "carol streams too (2 streams per server)")
st, p3, _, _ = play(cdave)
check(st == 429, "dave is refused: the server limit is 2 (%s %s)" % (st, detail(p3)[:100]))
for i in range(3):   # the "third play" bug: refused for hours after two earlier plays
    with db.tx() as c:
        c.execute("UPDATE peer_streams SET ended_at=? WHERE ended_at IS NULL", (int(time.time()),))
    st, px, _, _ = play(cbob)
    check(st == 200, "play #%d in a row after earlier ones ended is allowed" % (i + 3))
# names off
st, r, _, _ = req(BASE_B, "/api/sharing/peers/%d/names" % peer["id"], "PUT", {"expose_names": False}, cookies=cb)
with db.tx() as c:
    c.execute("UPDATE peer_streams SET ended_at=? WHERE ended_at IS NULL", (int(time.time()),))
st, px, _, _ = play(cbob)
useractivity.flush()
last = db.rows("SELECT * FROM activity WHERE kind='share_play' ORDER BY id DESC LIMIT 1")[0]
check(st == 200 and "bob" not in (last["actor"] or "") and "Harbor" in (last["actor"] or ""), "with names off the sharer sees only 'Person xxxx via Harbor' (%s)" % last["actor"])
req(BASE_B, "/api/sharing/peers/%d/names" % peer["id"], "PUT", {"expose_names": True}, cookies=cb)

section("quality cap, transcode limits")
check(fed._cap_profile({"max_quality": "720p", "max_mbps": 20, "allow_transcode": 1}, "1080p") == "720p", "a request above the cap is lowered to 720p")
check(fed._cap_profile({"max_quality": "1080p", "max_mbps": 4, "allow_transcode": 1}, "1080p") in ("480p", "720p"), "max_mbps lowers the rung")
try:
    fed._cap_profile({"max_quality": "1080p", "max_mbps": 20, "allow_transcode": 0}, "1080p")
    check(False, "allow_transcode=0 with a cap below original is refused")
except Exception as e:
    check(getattr(e, "status_code", 0) == 409, "allow_transcode=0 below original is refused (409)")


class _S:
    def __init__(self, player, age):
        self.player_id, self.last_access, self.destroyed = player, time.time() - age, False


saved = dict(transcode._sessions)
transcode._sessions.clear()
cap = transcode.max_transcodes()
for i in range(cap):
    transcode._sessions["l%d" % i] = _S("local%d" % i, 1)
check(transcode.peers_blocked(), "peers wait when local viewers use the slots")
transcode._sessions.clear()
if cap > 1:
    for i in range(cap - 2):
        transcode._sessions["l%d" % i] = _S("local%d" % i, 1)
    check(not transcode.peers_blocked(), "a peer may use a slot while one slot stays free for local viewers")
transcode._sessions.clear()
transcode._sessions.update(saved)

# ---------------------------------------------------------------- revoke
section("revoking")
st, p2, _, _ = play(ccarol)
ticket2 = p2["ticket"]
st, _, _, _ = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ticket2)
check(st == 200, "carol's stream is live before the revoke")
peer_a = db.row("SELECT * FROM peers")
st, r, _, _ = req(BASE_A, "/api/sharing/peers/%d/stop" % peer_a["id"], "POST", {}, cookies=ca)
check(st == 200, "A stops sharing with Harbor")
st, r, _, _ = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ticket2)
check(st == 403, "carol's ticket stops working at once")
check(db.row("SELECT COUNT(*) n FROM peer_streams WHERE ended_at IS NULL")["n"] == 0, "all of Harbor's live streams were ended")
ok = False
for _ in range(40):
    st, sh, _, _ = req(BASE_B, "/api/sharing", cookies=cb)
    if sh["peers"] and sh["peers"][0]["remote_state"] == "revoked_by_remote":
        ok = True
        break
    time.sleep(0.25)
check(ok, "B is told straight away and greys the libraries out")
st, libs, _, _ = req(BASE_B, "/api/libraries", cookies=cb)
rr = [l for l in libs if (l.get("id") or 0) < 0]
check(not rr, "2.7.1: the stopped libraries leave B at once (they used to linger greyed out until Remove)")
st, r, _, _ = play(cbob)
check(st in (403, 404, 409, 502), "playing a stopped share gives a clear refusal (%s %s)" % (st, detail(r)[:100]))
st, r, _, _ = req(BASE_B, "/api/sharing/peers/%d/dismiss" % sh["peers"][0]["id"], "POST", {}, cookies=cb)
st, sh2, _, _ = req(BASE_B, "/api/sharing", cookies=cb)
check(st == 200 and sh2["peers"][0]["remote_state"] == "ok", "Dismiss clears the notice")

# ---------------------------------------------------------------- code limits, renew, revoke invite
section("code limits, resend, revoke")
fed.reset_limits()
sts = [req(BASE_A, "/api/fed/hello?c=ZZZZ%08d" % i)[0] for i in range(10)]
check(sts[:8] == [404] * 8 and 429 in sts[8:], "wrong codes: 8 tries per address, then 429 (%s)" % sts)
fed.reset_limits()
st, il, _, _ = req(BASE_A, "/api/invites", cookies=ca)
iid_srv = inv_srv["id"]
old_code = inv_srv["share"]["code"]
st, rs, _, _ = req(BASE_A, "/api/invites/%d/resend" % iid_srv, "POST", {"send": False}, cookies=ca)
check(st == 200 and rs.get("share", {}).get("code") and rs["share"]["code"] != old_code, "resend makes a new code")
check(req(BASE_A, "/api/fed/hello?c=%s" % old_code)[0] == 404, "the old code stops working")
check(req(BASE_A, "/api/fed/hello?c=%s" % rs["share"]["code"])[0] == 200, "the new code works")
st, _, _, _ = req(BASE_A, "/api/invites/%d" % iid_srv, "DELETE", cookies=ca)
check(st == 200 and req(BASE_A, "/api/fed/hello?c=%s" % rs["share"]["code"])[0] == 404, "revoking the invite revokes its code")
st, ib, _, _ = req(BASE_A, "/api/invites", "POST", {"email": "twice@example.com", "kind": "both", "send": False}, cookies=ca)
c_first = ib["share"]["code"]
st, ib2, _, _ = req(BASE_A, "/api/invites", "POST", {"email": "twice@example.com", "kind": "both", "send": False}, cookies=ca)
check(req(BASE_A, "/api/fed/hello?c=%s" % c_first)[0] == 404, "a new invite to the same address retires the old code")
# an account accepted from a combined invite retires its code
tok_acc = ib2["link"].rsplit("/", 1)[1]
st, r, _, _ = req(BASE_A, "/api/invite/%s/accept" % tok_acc, "POST", {"username": "friend2", "password": "FriendPass14!"})
check(st == 200 and req(BASE_A, "/api/fed/hello?c=%s" % ib2["share"]["code"])[0] == 404, "accepting the account link retires the share code")

section("logs and files")
logs = Path(TMP, "b.log").read_text()
check("TestPass14" not in logs and "BobPass" not in logs, "no passwords in B's log")
for f in ("docs/design-2.7.0-server-sharing-codes.md",):
    pass

proc_b.terminate()
print()
if fails:
    print("FAILED: %d" % len(fails))
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
