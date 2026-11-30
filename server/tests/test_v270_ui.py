"""2.7.0 web UI in a real browser (Playwright, headless Chromium): Forgot password with a code, a temporary password and
the forced change, the Reset password dialog, the Invite dialog, and the share link landing page -> the recipient's own
server -> confirm -> libraries appear. Skips (exit 0) when Playwright is not installed.

    PYTHONPATH=<site> python3 tests/test_v270_ui.py

Made-up logins only; everything stays on 127.0.0.1 (the second server is reached as 'localhost' so its cookies are separate).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
try:
    from playwright.sync_api import sync_playwright
except Exception:
    print("playwright is not installed; skipping the browser test")
    sys.exit(0)

TMP = tempfile.mkdtemp(prefix="ms-v270ui-")
os.environ["MS_DATA_DIR"] = TMP + "/data-a"
os.environ["MS_SESSION_DAYS"] = "30"
import mock_smtp  # noqa: E402
SMTP = mock_smtp.start("starttls")
os.environ["MS_GMAIL_SMTP_HOST"] = "localhost"
os.environ["MS_GMAIL_SMTP_PORT"] = str(SMTP.port)
os.environ["MS_SMTP_CAFILE"] = mock_smtp.CAFILE
os.environ["MS_MAIL_BACKOFF_SCALE"] = "0.001"

from app import auth, db, keys, pwreset, server, settings  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


db.migrate()
keys.ensure()
auth.create_user("admin", "TestPass14!", is_admin=True, email="boss@example.com")
auth.create_user("viewer", "TestView14!", is_admin=False, email="viewer@example.com")
settings.put("server_name", "North")
now = int(time.time())
with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", ("Movies", "movies", TMP, 0, now))
    lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed) "
              "VALUES(?,?, 'video','movie','Heat','Heat',1995,8,?,0)", (lid, TMP + "/x.mp4", now))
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
A = "http://127.0.0.1:%d" % PORT_A
B = "http://localhost:%d" % PORT_B
settings.put("public_url", A)
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT_A, log_level="warning"), daemon=True).start()
child_b = r"""
import os, sys
os.environ["MS_DATA_DIR"] = %r
sys.path.insert(0, %r)
from app import auth, db, keys, server, settings, fed
db.migrate(); keys.ensure()
auth.create_user("admin", "TestPass14!", is_admin=True)
settings.put("server_name", "Harbor")
fed.check_link_url = lambda u: fed.check_peer_url(u, typed_by_admin=True)   # test only: a link address is plain http on loopback here
import uvicorn
uvicorn.run(server.app, host="127.0.0.1", port=%d, log_level="warning")
""" % (TMP + "/data-b", str(ROOT), PORT_B)
(Path(TMP) / "data-b").mkdir()
proc_b = subprocess.Popen([sys.executable, "-c", child_b], cwd=str(ROOT), stdout=open(TMP + "/b.log", "w"), stderr=subprocess.STDOUT)
for base in (A, "http://127.0.0.1:%d" % PORT_B):
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=0.3).read()
            break
        except Exception:
            time.sleep(0.1)

SHOTS = Path(os.environ.get("MS_SHOTS_DIR") or (TMP + "/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)


def login(page, base, user, pw):
    page.context.clear_cookies()
    page.goto(base + "/")
    page.wait_for_selector("#lu")
    page.fill("#lu", user)
    page.fill("#lp", pw)
    page.click("#loginf button[type=submit]")
    page.wait_for_selector("#shell:not(.hidden)", timeout=10000)
    page.wait_for_function("document.querySelector('#whoami').textContent.length > 0", timeout=10000)


with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(viewport={"width": 1100, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    print("forgot password, no mail set up")
    page.goto(A + "/")
    page.wait_for_selector("#pw-forgot")
    page.click("#pw-forgot")
    page.wait_for_selector("#forgotf")
    check("can't send email yet" in page.inner_text("#forgotf"), "ask-your-admin text when SMTP is not set up")
    check(page.locator("#fp-id").count() == 0, "no email form without SMTP")
    page.screenshot(path=str(SHOTS / "forgot-ask-admin.png"))
    page.click("#fp-code")
    page.wait_for_selector("#rc-in")
    u = db.row("SELECT * FROM users WHERE username='viewer'")
    _rid, tok, code = pwreset.create(u["id"], "admin_link", 1, 3600, "127.0.0.1")
    page.fill("#rc-in", code.lower())
    page.click("#rcf button[type=submit]")
    page.wait_for_selector("#resetf")
    check("viewer" in page.inner_text("#resetf").lower() or "v****r" in page.inner_text("#resetf").lower(), "reset form names the (masked) account")
    page.fill("#rs-p1", "FreshPass12!!")
    page.fill("#rs-p2", "FreshPass12!!")
    page.click("#resetf button[type=submit]")
    page.wait_for_selector("#shell:not(.hidden)", timeout=10000)
    page.wait_for_function("document.querySelector('#whoami').textContent.length > 0", timeout=10000)
    check(page.text_content("#whoami") == "viewer", "reset by code signs the person in")
    page.click("#logout")

    print("a mailed link opens the reset page")
    login(page, A, "admin", "TestPass14!")
    status = page.evaluate("""async () => { const r = await fetch('/api/settings/smtp', {method:'PUT', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({provider:'gmail', user:'%s', password:'%s', from_name:'North Host'})}); return r.status; }""" % (mock_smtp.USER, mock_smtp.PASSWORD))
    check(status == 200, "admin saves SMTP")
    page.click("#logout")
    page.wait_for_selector("#pw-forgot")
    page.click("#pw-forgot")
    page.wait_for_selector("#fp-id")
    page.fill("#fp-id", "viewer")
    page.click("#fp-send")
    page.wait_for_selector("#fp-ok:not(:empty)", timeout=8000)
    check("email address on file" in page.inner_text("#fp-ok"), "generic confirmation shown")
    import email as _email
    from email import policy
    raw = SMTP.received[-1]["data"]
    msg = _email.message_from_string(raw if isinstance(raw, str) else raw.decode("utf-8", "replace"), policy=policy.default)
    body = msg.get_body(preferencelist=("plain",)).get_content()
    link = re.search(r"(http://127\.0\.0\.1:\d+/#/reset/[A-Za-z0-9_-]+)", body).group(1)
    page2 = ctx.new_page()
    page2.goto(link)
    page2.wait_for_selector("#resetf", timeout=8000)
    page2.fill("#rs-p1", "MailedPass99!!")
    page2.fill("#rs-p2", "MailedPass99!!")
    page2.click("#resetf button[type=submit]")
    page2.wait_for_selector("#shell:not(.hidden)", timeout=10000)
    check(page2.text_content("#whoami") == "viewer", "the emailed link resets and signs in")
    check("/reset/" not in page2.url, "the token is removed from the address bar")
    page2.close()

    print("admin: Reset password dialog, temporary password, forced change")
    login(page, A, "admin", "TestPass14!")
    page.goto(A + "/#/settings/users")
    page.wait_for_selector("[data-pw]")
    row = page.locator("tr", has_text="viewer").locator("[data-pw]")
    row.click()
    page.wait_for_selector("#rp-temp")
    page.screenshot(path=str(SHOTS / "reset-dialog.png"))
    page.once("dialog", lambda d: d.accept())
    page.click("#rp-temp")
    page.wait_for_selector("#rp-pw")
    temp = page.inner_text("#rp-pw").strip()
    check(len(temp) >= 12, "temporary password is shown (%d characters)" % len(temp))
    page.click("#rp-link")
    page.wait_for_selector("#rp-linktxt")
    check("/#/reset/" in page.input_value("#rp-linktxt") and re.search(r"[A-Z2-9]{4}-[A-Z2-9]{4}", page.inner_text(".rp-code")), "link and TV code are shown")
    page.screenshot(path=str(SHOTS / "reset-link.png"))
    page.click("#rp-close")
    page.click("#logout")
    login_ctx = br.new_context(viewport={"width": 1100, "height": 900})
    vp = login_ctx.new_page()
    vp.goto(A + "/")
    vp.wait_for_selector("#lu")
    vp.fill("#lu", "viewer")
    vp.fill("#lp", temp)
    vp.click("#loginf button[type=submit]")
    vp.wait_for_selector("#pn", timeout=10000)
    check("Choose a new password" in vp.inner_text("#modal-box"), "temporary password forces the change dialog")
    check(vp.is_checked("#pso"), "'Sign out my other devices' is ticked by default")
    vp.fill("#pc", temp)
    vp.fill("#pn", "ChosenOwn88!!")
    vp.fill("#pn2", "ChosenOwn88!!")
    vp.evaluate("window.__beforeReload = 1")
    vp.click("#psave")
    vp.wait_for_function("!window.__beforeReload && document.querySelector('#whoami') && document.querySelector('#whoami').textContent === 'viewer' && "
                         "!document.querySelector('#shell').classList.contains('hidden') && document.querySelector('#modal').classList.contains('hidden')", timeout=15000)
    check(vp.text_content("#whoami") == "viewer", "after choosing a password the app opens")
    vp.goto(A + "/#/settings/account")
    vp.wait_for_selector("#cp-out")
    check(vp.is_checked("#cp-out") and vp.locator("#ae-email").count() == 1, "My account has the sign-out checkbox and an Email field")
    vp.screenshot(path=str(SHOTS / "my-account.png"))
    login_ctx.close()

    print("invite dialog and the share link")
    login(page, A, "admin", "TestPass14!")
    page.goto(A + "/#/settings/users")
    try:
        page.wait_for_selector("#u-invite", timeout=8000)
    except Exception:
        print("DEBUG view:", page.inner_text("#view")[:400], "| url", page.url, "| errors", errors)
        page.screenshot(path=str(SHOTS / "debug-users.png"))
        raise
    page.click("#u-invite")
    page.wait_for_selector("#iv-email")
    check(page.is_checked("input[name=ivk][value=both]"), "default is login + server code")
    page.screenshot(path=str(SHOTS / "invite-dialog.png"))
    page.check("input[name=ivk][value=server]")
    check(page.locator("#iv-acct").is_hidden() and page.locator("#iv-lim").is_visible(), "server-only hides the role and shows the limits")
    page.fill("#iv-email", "hoster@example.com")
    page.click("#iv-go")
    page.wait_for_selector(".share-code-big", timeout=10000)
    scode = page.inner_text(".share-code-big").strip()
    check(re.match(r"^[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}$", scode) is not None, "result shows the server code (%s)" % scode)
    page.screenshot(path=str(SHOTS / "invite-result.png"))
    page.click("#inv-done")

    print("share link -> recipient's own server")
    vis = br.new_context(viewport={"width": 1100, "height": 900})
    lp = vis.new_page()
    lp.on("pageerror", lambda e: errors.append(str(e)))
    lp.goto(A + "/#/share/" + scode.replace("-", ""))
    lp.wait_for_selector("#slf", timeout=10000)
    txt = lp.inner_text("#slf")
    check("Movies" in txt and "North" in txt and keys.fingerprint() in txt, "landing page names the libraries, server and fingerprint")
    lp.screenshot(path=str(SHOTS / "share-landing.png"))
    lp.fill("#sl-addr", B)
    lp.click("#slf button[type=submit]")
    lp.wait_for_url("**/#/add-share?**", timeout=10000)
    check(lp.url.startswith(B + "/"), "visitor is sent to their own server (%s)" % lp.url.split("#")[0])
    lp.wait_for_selector("#lu", timeout=10000)
    lp.fill("#lu", "admin")
    lp.fill("#lp", "TestPass14!")
    lp.click("#loginf button[type=submit]")
    lp.wait_for_selector("#as-go", timeout=15000)
    t2 = lp.inner_text("#view")
    check("Movies" in t2 and "matches the invite" in t2 and "North" in t2, "confirm page: libraries, fingerprint matches the invite")
    lp.screenshot(path=str(SHOTS / "add-share.png"))
    lp.click("#as-go")
    lp.wait_for_function("location.hash.indexOf('settings/sharing') >= 0", timeout=15000)
    lp.wait_for_selector("[data-remote]", timeout=10000)
    check("Movies" in lp.inner_text("[data-remote]") and "North" in lp.inner_text("[data-remote]"), "the shared library appears under Shared with me")
    lp.screenshot(path=str(SHOTS / "sharing-page.png"))
    check(db.row("SELECT COUNT(*) n FROM peers")["n"] == 1, "A now has the server as a peer")
    check(not errors, "no JavaScript errors in the browser (%s)" % errors[:2])
    br.close()

proc_b.terminate()
print()
if fails:
    print("FAILED: %d" % len(fails))
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
