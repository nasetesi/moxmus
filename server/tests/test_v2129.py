"""2.12.9: the per-user Auto-skip intros / Auto-skip credits setting is saved and comes back on reload.

Since 2.3 the phone Account screen, the web Account page and the Settings app saved
the toggles with PUT /api/me/prefs, which wrote them to the users table. But the
sign-in lookup in auth._load did not read the auto_skip_intro / auto_skip_credits
columns, so GET /api/me always said false. Reopening the Account screen showed the
toggles off, and the players (Android PlayerActivity, web player) never auto-skipped.

    PYTHONPATH=<site with fastapi/uvicorn/requests> python3 tests/test_v2129.py

Made-up logins only. The server runs in this process on 127.0.0.1 (no outside network).
"""
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2129-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ["MS_HTTPS"] = "off"
import requests  # noqa: E402
import uvicorn  # noqa: E402
from app import auth, db  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 12, 9),
      "version is 2.12.9 or later (%s)" % __version__)

authsrc = (ROOT / "app" / "auth.py").read_text()
check("u.auto_skip_intro" in authsrc and "u.auto_skip_credits" in authsrc,
      "sign-in lookup reads the auto-skip columns")

# the clients read the prefs from /api/me (phone Account, phone/TV player, web, Settings app)
android = ROOT.parent / "android" / "app" / "src" / "main" / "java" / "org" / "movinite" / "app"
if (android / "PhoneSettingsActivity.java").exists():
    psa = (android / "PhoneSettingsActivity.java").read_text()
    pa = (android / "PlayerActivity.java").read_text()
    check('api.putJson("/api/me/prefs"' in psa and 'api.getJson("/api/me")' in psa,
          "phone Account screen saves with PUT /api/me/prefs and reloads from /api/me")
    check('me.optBoolean("auto_skip_intro"' in pa and 'me.optBoolean("auto_skip_credits"' in pa,
          "Android player (phone and TV) reads auto-skip from /api/me")

db.migrate()
auth.create_user("admin", "TestPass14!", is_admin=True)
auth.create_user("viewer", "TestView14!", is_admin=False)

from app import server  # noqa: E402


def _port():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


PORT = _port()
BASE = "http://127.0.0.1:%d" % PORT
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning"),
                 daemon=True).start()
for _ in range(100):
    try:
        requests.get(BASE + "/api/health", timeout=0.3)
        break
    except Exception:
        time.sleep(0.1)


def login(user, pw, ua="MOXMUS-test/2.12.9"):
    s = requests.Session()
    s.headers["User-Agent"] = ua
    r = s.post(BASE + "/api/login", json={"username": user, "password": pw}, timeout=8)
    check(r.status_code == 200, "login %s -> %s" % (user, r.status_code))
    tok = (r.json() or {}).get("token")
    if tok:
        s.headers["Authorization"] = "Bearer " + tok
    return s


def prefs(s):
    m = s.get(BASE + "/api/me", timeout=8).json()
    return bool(m.get("auto_skip_intro")), bool(m.get("auto_skip_credits"))


def dbprefs(user):
    r = db.row("SELECT auto_skip_intro, auto_skip_credits FROM users WHERE username=?", (user,))
    return bool(r["auto_skip_intro"]), bool(r["auto_skip_credits"])


# the phone app sends "Movinite-Android/<ver>" and 0/1 values
phone = login("viewer", "TestView14!", "Movinite-Android/2.10.5")
check(prefs(phone) == (False, False), "defaults off (%s)" % (prefs(phone),))

r = phone.put(BASE + "/api/me/prefs", json={"auto_skip_intro": 1}, timeout=8)
check(r.status_code == 200 and r.json().get("auto_skip_intro") is True, "PUT intro on -> %s %s" % (r.status_code, r.text[:80]))
check(prefs(phone) == (True, False), "GET /api/me right after saving shows intro on (%s)" % (prefs(phone),))

r = phone.put(BASE + "/api/me/prefs", json={"auto_skip_credits": 1}, timeout=8)
check(r.status_code == 200 and r.json().get("auto_skip_credits") is True, "PUT credits on -> %s" % r.status_code)
check(prefs(phone) == (True, True), "GET /api/me shows both on (%s)" % (prefs(phone),))
check(dbprefs("viewer") == (True, True), "both saved in the users table")

# reopen the Account screen later (auth cache is 5 s): still on
time.sleep(5.5)
check(prefs(phone) == (True, True), "still on after the sign-in cache expires (%s)" % (prefs(phone),))

# app restart / another device: a new sign-in sees the same account setting
again = login("viewer", "TestView14!", "Movinite-Android/2.10.7")
check(prefs(again) == (True, True), "new sign-in (app relaunch) shows both on (%s)" % (prefs(again),))
web = login("viewer", "TestView14!", "Mozilla/5.0")
check(prefs(web) == (True, True), "web browser sign-in of the same account shows both on (%s)" % (prefs(web),))

# turning one off keeps the other
r = again.put(BASE + "/api/me/prefs", json={"auto_skip_intro": 0}, timeout=8)
check(r.status_code == 200, "PUT intro off -> %s" % r.status_code)
check(prefs(phone) == (False, True), "intro off, credits still on (%s)" % (prefs(phone),))
r = again.put(BASE + "/api/me/prefs", json={"auto_skip_credits": False}, timeout=8)
check(prefs(web) == (False, False), "credits off with JSON false (%s)" % (prefs(web),))
check(dbprefs("viewer") == (False, False), "both off in the users table")

# boolean true from a JSON body
again.put(BASE + "/api/me/prefs", json={"auto_skip_intro": True, "auto_skip_credits": True}, timeout=8)
check(prefs(again) == (True, True), "JSON true turns both on (%s)" % (prefs(again),))

# per user: another account is not affected
adm = login("admin", "TestPass14!")
check(prefs(adm) == (False, False), "another account keeps its own setting (admin off)")

print("\n%d fail(s)" % len(fails))
sys.exit(1 if fails else 0)
