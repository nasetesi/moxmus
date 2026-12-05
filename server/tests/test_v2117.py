"""2.11.7 / 2.12.2: Getting started -- the first-time setup guide, in a real headless Chrome on a brand-new server.

2.12.2 moved the guide from a panel on Settings to a button in the middle of the top bar with a drop-down of the steps (this
file followed it). Walks a real first run: sign in, see the closed button, open the menu, add a library from its first step, watch
the library and scan steps tick from real state, tick a manual step, hide and re-open it from Settings, phone width, and check that
a non-admin and the apps (Android WebView user agents, the MSAndroid bridge, Roku) never see it. Synthetic media (ffmpeg test
patterns) and fake logins only.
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
        check(pg.locator("#gs-wrap:visible").count() == 0, "nothing of the guide on the sign-in page")
        pg.fill("#lu", "setup-admin"); pg.fill("#lp", "Fake-Pass-2117")
        pg.click("#loginf button[type=submit]")
        pg.wait_for_selector("#addlib0", timeout=20000)
        pg.wait_for_function("() => document.querySelector('#gs-n') && document.querySelector('#gs-n').textContent.includes('of 8')", timeout=15000)

        # ---- the button: in the top bar, centered, closed by default
        check(pg.is_visible("#gs-btn") and "Getting started" in pg.inner_text("#gs-btn"), "a Getting started button is in the top bar")
        check(pg.locator(".top #gs-wrap").count() == 1 and pg.locator("#view #gs-wrap, #view .setup-guide, #setup-guide").count() == 0, "it is in the top bar, not a panel in the page")
        check("1 of 8" in pg.inner_text("#gs-btn"), "it shows the progress on an empty server (%s)" % pg.inner_text("#gs-btn").replace("\n", " "))
        check(pg.is_hidden("#gs-menu") and pg.get_attribute("#gs-btn", "aria-expanded") == "false", "the menu is closed by default")
        c = pg.evaluate("() => { const t = document.querySelector('.top').getBoundingClientRect(), b = document.querySelector('#gs-btn').getBoundingClientRect(); return [(t.left + t.right) / 2, (b.left + b.right) / 2] }")
        check(abs(c[0] - c[1]) < 30, "the button is centered in the top bar (bar %.0f, button %.0f)" % tuple(c))
        check(pg.is_visible("#gs-link"), "the Welcome page keeps its Getting started link")
        shot(pg, "01-top-bar-closed.png")

        # ---- open it
        pg.click("#gs-btn")
        pg.wait_for_selector("#gs-menu:not(.hidden)", timeout=5000)
        check(pg.get_attribute("#gs-btn", "aria-expanded") == "true", "the button reports it is expanded")
        check(pg.locator(".gs-row").count() == 8, "eight steps")
        check(pg.locator(".gs-row.done").count() == 1 and "1 of 8 done" in pg.inner_text("#gs-prog"), "only the administrator step is done")
        check(pg.locator(".gs-row.cur .gs-t").inner_text().startswith("Add your first library"), "the next step is highlighted: Add your first library (%s)" % pg.locator(".gs-row.cur .gs-t").inner_text().replace("\n", " "))
        txt = pg.inner_text("#gs-menu")
        check(not re.search(r"\b(192\.168|10\.\d+\.\d+|172\.(1[6-9]|2\d|3[01]))\.\d+", txt), "no private addresses in the menu text")
        shot(pg, "02-menu-open-empty.png")
        pg.keyboard.press("Escape")
        check(pg.is_hidden("#gs-menu"), "Escape closes the menu")
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        pg.mouse.click(30, 700)
        check(pg.is_hidden("#gs-menu"), "a click elsewhere closes the menu")

        # ---- the first step opens the Add library dialog
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        pg.click('.gs-item[data-go="library"]')
        pg.wait_for_selector("#al-path", timeout=10000)
        check(pg.is_hidden("#gs-menu"), "choosing a step closes the menu")
        pg.fill("#al-name", "Movies"); pg.fill("#al-path", str(movies))
        pg.click("#al-save")
        pg.wait_for_function("() => location.hash.startsWith('#/library/')", timeout=20000)
        pg.wait_for_function("() => document.querySelector('#gs-n').textContent.startsWith('2 of 8') || document.querySelector('#gs-n').textContent.startsWith('3 of 8')", timeout=30000)
        check(True, "the library step ticks after a library is added")
        pg.wait_for_function("() => document.querySelector('#gs-n').textContent.startsWith('3 of 8')", timeout=90000)
        check(True, "the scan step ticks when the first scan has found titles (%s)" % pg.inner_text("#gs-btn").replace("\n", " "))
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        cur = pg.locator(".gs-row.cur .gs-t").inner_text()
        check(cur.startswith("Add a TMDB key"), "the next step moves on (%s)" % cur.replace("\n", " "))
        shot(pg, "03-menu-after-first-scan.png")
        pg.click('.gs-item[data-go="users"]')
        pg.wait_for_function("() => location.hash === '#/settings/users'", timeout=5000)
        check(True, "choosing 'Add people' goes to Settings > Users")

        # ---- a user makes the users step tick (through the real UI call)
        pg.wait_for_selector(".users-tbl", timeout=15000)
        pg.click(".add-user summary")
        pg.fill("#nu", "fake-viewer"); pg.fill("#nup", "Fake-Viewer-2117")
        pg.click("#nuadd")
        pg.wait_for_function("() => document.querySelector('#gs-n').textContent.startsWith('4 of 8')", timeout=20000)
        check(True, "adding a user ticks the users step at once")

        # ---- manual tick (kept in the browser); the menu stays open while ticking
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        pg.click('[data-tick="apps"]')
        check(pg.get_attribute('[data-tick="apps"]', "aria-checked") == "true" and pg.is_visible("#gs-menu"), "a manual step can be ticked")
        check("5 of 8" in pg.inner_text("#gs-btn"), "the count follows (%s)" % pg.inner_text("#gs-btn").replace("\n", " "))
        pg.reload(); pg.wait_for_selector("#gs-btn", timeout=15000)
        pg.wait_for_function("() => document.querySelector('#gs-n').textContent.startsWith('5 of 8')", timeout=15000)
        check(pg.is_hidden("#gs-menu"), "after a reload the menu is closed again, and the tick survived")

        # ---- hide, and bring it back from Settings
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        pg.click("#gs-hide")
        check(pg.locator("#gs-wrap:visible").count() == 0, "Hide guide takes the button off the top bar")
        pg.goto(BASE + "/#/settings/system"); pg.wait_for_selector("#net-panel", timeout=15000); pg.wait_for_selector("#sg-open", timeout=15000)
        check(pg.locator("#gs-wrap:visible").count() == 0, "it stays hidden on other pages")
        shot(pg, "04-hidden-reopen-in-settings.png")
        pg.click("#sg-open")
        pg.wait_for_selector("#gs-menu:not(.hidden)", timeout=5000)
        check(pg.is_visible("#gs-btn") and pg.locator("#sg-open").count() == 0, "Settings has a button that brings it back")
        pg.keyboard.press("Escape")

        # ---- each step goes to a real Settings tab (or a dialog / the download page)
        tabs = set(pg.eval_on_selector_all(".set-tabs button", "els => els.map(e => e.dataset.href.split('/')[2])"))
        went = {}
        for sid in ("admin", "library", "scan", "tmdb", "users", "share", "remote"):
            pg.goto(BASE + "/#/home"); pg.wait_for_selector("#gs-btn", timeout=15000)
            pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
            pg.click('.gs-item[data-go="%s"]' % sid)
            pg.wait_for_function("() => location.hash.startsWith('#/settings/')", timeout=5000)
            went[sid] = pg.evaluate("() => location.hash.split('/')[2]")
        check(all(t in tabs for t in went.values()), "every in-app step opens a Settings tab that exists (%s)" % went)
        check(went["scan"] == "scans" and went["tmdb"] == "metadata" and went["users"] == "users" and went["share"] == "sharing" and went["library"] == "libraries" and went["remote"] == "system" and went["admin"] == "account",
              "and the right one for each step")
        with ctx.expect_page() as popup:
            pg.goto(BASE + "/#/home"); pg.wait_for_selector("#gs-btn", timeout=15000)
            pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
            pg.click('.gs-item[data-go="apps"]')
        check("moxmus.com/download" in popup.value.url or popup.value.url.startswith("https://moxmus.com"), "'Connect your apps' opens moxmus.com/download in a new tab")
        popup.value.close()

        # ---- phone width: compact button, menu fits the screen
        mp = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mp.add_cookies([c for c in ctx.cookies()])
        ph = mp.new_page()
        ph.goto(BASE + "/#/home"); ph.wait_for_selector("#gs-btn", timeout=15000)
        ph.evaluate("() => { const k = Object.keys(localStorage).find(k => k.startsWith('mx_setup_guide')); const o = JSON.parse(localStorage.getItem(k) || '{}'); o.dismissed = false; localStorage.setItem(k, JSON.stringify(o)); }")
        ph.reload(); ph.wait_for_selector("#gs-btn", timeout=15000)
        ph.wait_for_function("() => document.querySelector('#gs-n').textContent.includes('of 8')", timeout=15000)
        check(ph.is_hidden(".gs-lab") and ph.is_visible("#gs-n"), "phone: compact button (just the progress)")
        bw = ph.evaluate("() => { const b = document.querySelector('#gs-btn').getBoundingClientRect(); return [b.left, b.right, innerWidth] }")
        check(bw[0] > 0 and bw[1] < bw[2] and abs((bw[0] + bw[1]) / 2 - bw[2] / 2) < 40, "phone: the button is in the middle of the top bar (%s)" % bw)
        shot(ph, "05-phone-closed.png")
        ph.click("#gs-btn"); ph.wait_for_selector("#gs-menu:not(.hidden)")
        r = ph.evaluate("() => { const m = document.querySelector('#gs-menu').getBoundingClientRect(); return [m.left, m.right, m.top, m.bottom, innerWidth, innerHeight] }")
        check(r[0] >= 0 and r[1] <= r[4] and r[3] <= r[5], "phone: the menu fits the screen (%s)" % r)
        over = ph.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, "no sideways scroll at phone width (%s px over)" % over)
        shot(ph, "06-phone-open.png")
        mp.close()

        # ---- not for non-admins
        viewer = auth.create_user("fake-view-only", "Fake-View-2117", role="view", must_change=False)
        tv = auth.new_session(viewer)
        vc = br.new_context(viewport={"width": 1280, "height": 800})
        vc.add_cookies([{"name": auth.COOKIE, "value": tv, "url": BASE}])
        vp = vc.new_page()
        vp.goto(BASE + "/#/settings/account"); vp.wait_for_selector(".set-tabs", timeout=15000)
        vp.wait_for_timeout(1500)
        check(vp.locator("#gs-wrap:visible, #sg-open").count() == 0, "a non-admin sees no Getting started")
        vc.close()

        # ---- not in the apps (2.12.2): the Android app's WebView, its bridge, a generic Android WebView, Roku
        ua0 = pg.evaluate("() => navigator.userAgent")
        cases = [
            ("Android app (phone) user agent", dict(user_agent=ua0 + " MediaServerAndroid/2.9.0 MovinitePlayer"), None),
            ("Android TV app user agent", dict(user_agent=ua0 + " MediaServerAndroid/2.9.0 AndroidTV"), None),
            ("MSAndroid JavaScript bridge", {}, "window.MSAndroid = { isTv: function () { return false; } };"),
            ("generic Android WebView", dict(user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/AP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0 Mobile Safari/537.36"), None),
            ("Roku user agent", dict(user_agent="Roku/DVP-13.0 (13.0.0.4150)"), None),
        ]
        for label, kw, init in cases:
            ac = br.new_context(viewport={"width": 1280, "height": 800}, **kw)
            ac.add_cookies([c for c in ctx.cookies()])
            if init:
                ac.add_init_script(init)
            ap = ac.new_page()
            ap.goto(BASE + "/#/home"); ap.wait_for_selector("#shell:not(.hidden) #view > *", timeout=20000)
            ap.wait_for_timeout(1500)
            check(ap.locator("#gs-wrap:visible, #gs-btn:visible, #gs-link:visible").count() == 0 and ap.evaluate("() => document.documentElement.classList.contains('in-app')"), "%s: no Getting started" % label)
            ap.goto(BASE + "/#/settings/system"); ap.wait_for_selector("#net-panel", timeout=15000)
            check(ap.locator("#sg-open, #gs-wrap:visible").count() == 0, "%s: none on Settings either, and no 'show it' button" % label)
            ac.close()

        check(not errs, "no page errors (%s)" % errs[:3])
        br.close()


main()
