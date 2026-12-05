"""2.11.7: Settings > Getting started -- the first-time setup guide, in a real headless Chrome on a brand-new server.

Walks the real first run: create the administrator, see the Welcome page and the guide, add a library from the guide's
button, watch the library and scan steps tick from real state, collapse / dismiss / re-open, tick a manual step, and check
that a non-admin sees no guide. Synthetic media (ffmpeg test patterns) and fake logins only.
Set SG_SHOTS=/some/dir to also save screenshots. Skips when Playwright, Chrome or ffmpeg is missing.

    python3 tests/test_v2117.py
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2117-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
from app import auth, db  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError as e:
    print("skip: Playwright is not installed (%s)" % e)
    sys.exit(0)
if not shutil.which("google-chrome") or not shutil.which("ffmpeg"):
    print("skip: google-chrome or ffmpeg is not installed")
    sys.exit(0)

SHOTS = Path(os.environ["SG_SHOTS"]) if os.environ.get("SG_SHOTS") else None
if SHOTS:
    SHOTS.mkdir(parents=True, exist_ok=True)
fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def shot(pg, name):
    if SHOTS:
        pg.screenshot(path=str(SHOTS / name), full_page=True)


s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
BASE = "http://127.0.0.1:%d" % PORT


def req(path, tok, method="GET", body=None):
    h = {"Cookie": "%s=%s" % (auth.COOKIE, tok)}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=h), timeout=60) as r:
        return json.loads(r.read())


def make_media(root):
    F = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for name in ("Harbor Days (2019)", "Ember Road (2021)", "North Light (2022)"):
        d = Path(root) / name
        d.mkdir(parents=True, exist_ok=True)
        subprocess.run(F + ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "3",
                            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(d / (name + ".mp4"))], check=True)


def main():
    movies = Path(TMP) / "media" / "movies"
    make_media(movies)
    db.migrate()
    # 2.12.1: a new server now opens the setup wizard (tests/test_v2121.py). This test keeps checking the 2.11.7 guide on a
    # server whose administrator was made the pre-wizard way (install.sh --create-admin / a 2.11.x install): no wizard.
    auth.create_user("setup-admin", "Fake-Pass-2117", is_admin=True)
    log = open(Path(TMP) / "server.log", "w")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
                           cwd=str(ROOT), env=dict(os.environ), stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=2); break
            except Exception:
                time.sleep(0.2)
        run(movies)
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:
            srv.kill()
        log.close()
    srv_log = open(Path(TMP) / "server.log").read()
    check("Traceback" not in srv_log, "no traceback in the server log")
    if fails:
        print(srv_log[-4000:])
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)


def run(movies):
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
        ctx = br.new_context(viewport={"width": 1280, "height": 900})
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)

        # ---- first sign-in of the administrator (made before the server started; 2.12.1 has no one-form first run)
        pg.goto(BASE + "/", wait_until="domcontentloaded")
        pg.wait_for_selector("#loginf", timeout=20000)
        check(pg.locator("#fr").count() == 0, "an administrator made outside the wizard: no setup wizard")
        shot(pg, "01-first-run-create-admin.png")
        pg.fill("#lu", "setup-admin"); pg.fill("#lp", "Fake-Pass-2117")
        pg.click("#loginf button[type=submit]")
        pg.wait_for_selector("#addlib0", timeout=20000)
        check(pg.is_visible("#gs-link"), "the Welcome page links to the Getting started guide")
        shot(pg, "02-welcome-no-library.png")
        pg.click("#gs-link")
        pg.wait_for_selector("#setup-guide", timeout=15000)

        # ---- an empty server: the guide is open, only the admin step is done
        check(pg.locator(".sg-step").count() == 8, "eight steps")
        check(pg.locator(".sg-step.done").count() == 1 and "1 of 8 done" in pg.inner_text(".sg-head"), "only the administrator step is done (%s)" % pg.inner_text(".sg-head").replace("\n", " "))
        check(pg.is_visible("#sg-body"), "a server with no library opens the guide expanded")
        txt = pg.inner_text("#sg-body")
        for want in ("+ Add library", "Folder on this server", "SMB / Windows share", "NFS share", "Browse", "Automatic scan", "+ Invite by email", "Add a user by hand",
                     "All libraries", "Photos", "Create a link", "Add a shared server", "Trusted proxies", "Public address", "Approve a TV sign-in", "192.0.2.10"):
            check(want in txt, "guide mentions '%s'" % want)
        check(not re.search(r"\b(192\.168|10\.\d+\.\d+|172\.(1[6-9]|2\d|3[01]))\.\d+", txt), "no private addresses in the guide text (public text uses 192.0.2.10 and example.com)")
        check(pg.locator(".sg-step.cur .sg-t b").inner_text() == "Add your first library", "the current step is 'Add your first library'")
        shot(pg, "03-guide-empty-server.png")

        # ---- add the library from the guide's own button
        pg.click(".sg-step.cur [data-sg-add]")
        pg.wait_for_selector("#al-path", timeout=10000)
        pg.fill("#al-name", "Movies"); pg.fill("#al-path", str(movies))
        shot(pg, "04-add-library-dialog.png")
        pg.click("#al-save")
        pg.wait_for_function("() => location.hash.startsWith('#/library/')", timeout=20000)
        pg.goto(BASE + "/#/settings/libraries")
        pg.wait_for_selector(".lib-tbl", timeout=15000); pg.wait_for_selector("#setup-guide", timeout=15000)
        try:
            pg.wait_for_function("() => document.querySelectorAll('.sg-step.done').length >= 2", timeout=20000)
        except Exception:
            print("DEBUG", pg.evaluate("() => JSON.stringify([localStorage.getItem(Object.keys(localStorage).find(k => k.startsWith('mx_setup_guide'))), document.querySelector('#setup-guide') && document.querySelector('#setup-guide').innerText.slice(0, 200), location.hash])"))
            raise
        check(True, "the library step ticks after a library is added")
        pg.wait_for_function("() => document.querySelectorAll('.sg-step.done').length >= 3", timeout=60000)
        check("3 of 8 done" in pg.inner_text(".sg-head"), "the scan step ticks when the first scan has found titles (%s)" % pg.inner_text(".sg-head").replace("\n", " "))
        check(pg.locator(".sg-step.cur .sg-t b").inner_text() == "Add people and choose their libraries" or "TMDB" in pg.locator(".sg-step.cur .sg-t b").inner_text(),
              "the current step moves on (%s)" % pg.locator(".sg-step.cur .sg-t b").inner_text())
        shot(pg, "05-guide-after-first-scan.png")

        # ---- a user makes the users step tick (through the real UI call)
        pg.goto(BASE + "/#/settings/users")
        pg.wait_for_selector(".users-tbl", timeout=15000); pg.wait_for_selector("#setup-guide", timeout=15000)
        check(pg.locator("#setup-guide").count() == 1 and pg.evaluate("() => { const g = document.querySelector('#setup-guide'); const t = document.querySelector('.set-tabs'); return !!g && !!t && g.previousElementSibling === t; }"), "the guide sits right under the tabs on the Users tab")
        pg.click(".add-user summary")
        pg.fill("#nu", "fake-viewer"); pg.fill("#nup", "Fake-Viewer-2117")
        pg.click("#nuadd")
        pg.wait_for_function("() => document.querySelectorAll('.sg-step.done').length >= 4", timeout=20000)
        check(True, "adding a user ticks the users step at once")

        # ---- manual tick, collapse, dismiss, re-open (kept in the browser)
        pg.click('[data-tick="apps"]')
        check(pg.get_attribute('[data-tick="apps"]', "aria-checked") == "true", "a manual step can be ticked")
        pg.reload(); pg.wait_for_selector("#setup-guide", timeout=15000)
        pg.wait_for_selector("#sg-body", timeout=5000)
        check(True, "a guide that was open while setting up stays open (it does not collapse by itself when the scan finishes)")
        check(pg.get_attribute('[data-tick="apps"]', "aria-checked") == "true", "the manual tick survived a reload")
        pg.click("#sg-toggle")
        check(pg.locator("#sg-body").count() == 0 and "Next:" in pg.inner_text("#setup-guide"), "Hide steps collapses the guide and names the next step (%s)" % pg.inner_text("#setup-guide").replace("\n", " "))
        pg.reload(); pg.wait_for_selector("#setup-guide", timeout=15000)
        check(pg.locator("#sg-body").count() == 0, "collapsed stays collapsed after a reload")
        pg.click("#sg-toggle"); pg.wait_for_selector("#sg-body")
        pg.click("#sg-dismiss")
        pg.wait_for_selector("#sg-open", timeout=5000)
        check(pg.locator("#setup-guide").count() == 0, "Dismiss removes the guide")
        shot(pg, "07-guide-dismissed-reopen-button.png")
        pg.goto(BASE + "/#/settings/system"); pg.wait_for_selector("#net-panel", timeout=15000); pg.wait_for_selector("#sg-open", timeout=15000)
        check(pg.locator("#setup-guide").count() == 0, "dismissed on every Settings tab")
        pg.click("#sg-open")
        pg.wait_for_selector("#sg-body", timeout=5000)
        check(pg.is_visible("#setup-guide"), "the Getting started guide button brings it back, open")
        shot(pg, "08-guide-reopened-system-tab.png")

        # ---- each step's links go to a real tab
        hrefs = pg.eval_on_selector_all("#sg-body a[href^='#/settings/']", "els => [...new Set(els.map(e => e.getAttribute('href').split('/')[2]))]")
        tabs = set(pg.eval_on_selector_all(".set-tabs button", "els => els.map(e => e.dataset.href.split('/')[2])"))
        check(hrefs and set(hrefs) <= tabs, "every in-app link in the guide is a Settings tab that exists (%s)" % hrefs)

        # ---- phone width
        mp = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        mp.add_cookies([c for c in ctx.cookies()])
        ph = mp.new_page()
        ph.goto(BASE + "/#/settings/libraries"); ph.wait_for_selector("#setup-guide", timeout=15000)
        ph.evaluate("() => localStorage.clear()"); ph.reload(); ph.wait_for_selector("#setup-guide", timeout=15000)
        check(ph.locator("#sg-body").count() == 0 and "Next:" in ph.inner_text("#setup-guide"), "an established server (titles scanned) whose owner never opened the guide starts collapsed")
        shot(ph, "06-guide-collapsed-phone.png")
        ph.click("#sg-toggle")
        ph.wait_for_selector("#sg-body")
        over = ph.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, "no sideways scroll at phone width (%s px over)" % over)
        shot(ph, "09-guide-phone.png")
        mp.close()

        # ---- not for non-admins
        viewer = auth.create_user("fake-view-only", "Fake-View-2117", role="view", must_change=False)
        tv = auth.new_session(viewer)
        vc = br.new_context(viewport={"width": 1280, "height": 800})
        vc.add_cookies([{"name": auth.COOKIE, "value": tv, "url": BASE}])
        vp = vc.new_page()
        vp.goto(BASE + "/#/settings/account"); vp.wait_for_selector(".set-tabs", timeout=15000)
        vp.wait_for_timeout(1500)
        check(vp.locator("#setup-guide, #sg-open").count() == 0, "a non-admin sees no guide")
        vc.close()

        check(not errs, "no page errors (%s)" % errs[:3])
        br.close()


main()
