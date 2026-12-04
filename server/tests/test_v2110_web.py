"""2.11.0: the web Photos pages in a real headless Chrome -- Add library (Photos + fallback field), Albums / Timeline,
the viewer (keys, clips, details), the slideshow, TV Back, and photo sharing through Settings → Users (same picker as movies and music). Synthetic photos only.
Skips when Playwright or Chrome is missing.

    python3 tests/test_v2110_web.py
"""
import json
import os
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
TMP = tempfile.mkdtemp(prefix="ms-v2110w-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
from app import auth, db  # noqa: E402
sys.path.insert(0, str(HERE))
import make_photomedia  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError as e:
    print("skip: Playwright is not installed (%s)" % e)
    sys.exit(0)
if not shutil.which("google-chrome"):
    print("skip: google-chrome is not installed")
    sys.exit(0)

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
BASE = "http://127.0.0.1:%d" % PORT


def req(path, tok, method="GET", body=None):
    h = {"Cookie": "%s=%s" % (auth.COOKIE, tok)}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=h), timeout=60) as r:
        return json.loads(r.read())


def main():
    lib_dir = Path(TMP) / "primary" / "Photos"
    make_photomedia.main(lib_dir)
    fb_dir = Path(TMP) / "fallback" / "Photos"
    shutil.copytree(lib_dir, fb_dir)
    db.migrate()
    admin = auth.create_user("admin2110w", "AdminPass2110w!", role="admin", must_change=False)
    viewer = auth.create_user("viewer2110w", "ViewPass2110w!", role="view", must_change=False)
    ta, tv = auth.new_session(admin), auth.new_session(viewer)
    log = open(Path(TMP) / "server.log", "w")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
                           cwd=str(ROOT), env=dict(os.environ), stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=2); break
            except Exception:
                time.sleep(0.2)
        lib = req("/api/libraries", ta, "POST", {"name": "Family Photos", "kind": "photos", "source": {"type": "local", "path": str(lib_dir)},
                                                 "fallback_path": str(fb_dir), "scan_interval_h": 0})
        for _ in range(300):
            L = [x for x in req("/api/libraries", ta) if x["id"] == lib["id"]][0]
            if (L.get("scan") or {}).get("state") in ("done", "error"):
                break
            time.sleep(0.2)
        run(lib["id"], ta, tv, viewer)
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


def run(lid, ta, tv, viewer_id):
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])

        def page_for(tok, tvmode=False, viewport=None):
            ctx = br.new_context(viewport=viewport or {"width": 1280, "height": 800})
            ctx.add_cookies([{"name": auth.COOKIE, "value": tok, "url": BASE}])
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
            if tvmode:
                pg.add_init_script("window.MSAndroid = window.MSAndroid || { isTv: () => true };")
            pg.goto(BASE + "/", wait_until="domcontentloaded")
            pg.wait_for_selector("#navlibs", state="attached", timeout=20000)
            return pg, errs

        # ------------------------------------------------ admin, desktop
        pg, errs = page_for(ta)
        pg.wait_for_selector('#navlibs a[data-nav="lib%d"]' % lid, timeout=15000)
        nav = pg.inner_html('#navlibs a[data-nav="lib%d"]' % lid)
        check("Family Photos" in nav and "<svg" in nav, "the photos library is in the side bar with an icon")
        pg.goto(BASE + "/#/library/%d" % lid); pg.wait_for_selector(".ph-album", timeout=15000); pg.screenshot(path=str(Path(TMP) / "photos-header.png"))
        names = pg.eval_on_selector_all(".ph-album b", "els => els.map(e => e.textContent)")
        check(names == ["2019 Trip", "Old Camera", "Phone"], "Albums lists the top folders (%s)" % names)
        check(pg.is_visible(".ph-tabs a:has-text('Albums')") and pg.is_visible(".ph-tabs a:has-text('Timeline')") and pg.is_visible("#ph-slide"),
              "Albums, Timeline and Slideshow stay on the Photos screen")
        check(not pg.query_selector("#ph-access") and not pg.query_selector("#ph-scan") and "Who can see" not in pg.inner_text(".ph-head"),
              "Who can see and Scan are not on the Photos header")
        pg.click('.ph-album:has-text("2019 Trip")'); pg.wait_for_function("() => location.hash.includes('/albums/2019')")
        pg.wait_for_selector(".ph-album b:text('Day 1')", timeout=10000)
        check(pg.inner_text(".ph-crumbs").replace("\u203a", ">").split() [:4] == ["All", "albums", ">", "2019"], "breadcrumb All albums > 2019 Trip (%s)" % pg.inner_text(".ph-crumbs"))
        pg.click('.ph-album:has-text("Day 1")'); pg.wait_for_selector("#ph-grid .ph-tile", timeout=10000)
        tiles = pg.eval_on_selector_all("#ph-grid .ph-tile", "els => els.map(e => e.className)")
        check(len(tiles) == 3 and sum("clip" in t for t in tiles) == 1, "Day 1 grid: 2 photos + 1 clip (%s)" % tiles)
        pg.wait_for_function("() => [...document.querySelectorAll('#ph-grid img')].every(i => i.complete && i.naturalWidth > 0)", timeout=15000)
        check(True, "every thumbnail loads")
        # viewer
        pg.click("#ph-grid .ph-tile >> nth=0"); pg.wait_for_selector("#phbox img.ph-media", timeout=10000)
        pg.wait_for_function("() => { const i = document.querySelector('#phbox img.ph-media'); return i && i.naturalWidth > 0; }", timeout=10000)
        info = pg.inner_text("#phbox .ph-info")
        check("1 of 3" in info and "2019" in info, "viewer shows the date and 1 of 3 (%s)" % info)
        pg.keyboard.press("ArrowRight"); pg.wait_for_function("() => document.querySelector('#phbox .ph-info').textContent.includes('2 of 3')")
        check(True, "ArrowRight goes to the next photo")
        pg.keyboard.press("ArrowUp"); pg.wait_for_selector("#phbox .ph-detail:not([hidden]) >> text=Location", timeout=10000)
        det = pg.inner_text("#phbox .ph-detail")
        check("Camera" in det and "TestCam" in det and "Download original" in det, "admin details: camera and Download original")
        check("40.5" not in det and "111.9" not in det and "-111" not in det, "details never show coordinates")
        # the clip
        for _ in range(3):
            if pg.query_selector("#phbox video"):
                break
            pg.keyboard.press("ArrowRight"); pg.wait_for_timeout(300)
        vsrc = pg.get_attribute("#phbox video", "src") or ""
        check(vsrc.endswith("/clip"), "the clip plays from /clip (%s)" % vsrc)
        pg.wait_for_function("() => { const v = document.querySelector('#phbox video'); return v && v.readyState >= 1 && v.duration > 0; }", timeout=20000)
        check(True, "the browser loads the clip")
        pg.keyboard.press("Escape"); pg.wait_for_function("() => !document.getElementById('phbox')")
        check(True, "Escape closes the viewer")
        # slideshow from the album page (walks the sub-folders too)
        pg.goto(BASE + "/#/library/%d/albums/%s" % (lid, "2019%20Trip")); pg.wait_for_selector("#ph-slide", timeout=10000)
        pg.evaluate("() => { window.__t0 = Date.now(); }")
        pg.click("#ph-slide"); pg.wait_for_selector("#phbox.playing", timeout=10000)
        info = pg.inner_text("#phbox .ph-info")
        check("1 of 4" in info, "slideshow of 2019 Trip covers Day 1 + Day 2 (%s)" % info)
        pg.wait_for_function("() => document.querySelector('#phbox .ph-info').textContent.includes('2 of 4')", timeout=12000)
        check(True, "the slideshow advances by itself")
        pg.keyboard.press("Enter"); pg.wait_for_function("() => !document.querySelector('#phbox').classList.contains('playing')")
        check(True, "Enter pauses the slideshow")
        shot = Path(TMP) / "viewer.png"; pg.screenshot(path=str(shot))
        pg.keyboard.press("Escape")
        # timeline
        pg.click(".ph-tabs a:has-text('Timeline')"); pg.wait_for_selector(".ph-year", timeout=10000)
        years = pg.eval_on_selector_all(".ph-year", "els => els.map(e => e.textContent)")
        check(years[:1] == ["2024"] or "2019" in years, "Timeline groups by year (%s)" % years)
        months = pg.eval_on_selector_all(".ph-album b", "els => els.map(e => e.textContent)")
        check(any("July 2019" in m for m in months), "July 2019 is a month (%s)" % months)
        pg.click('.ph-album:has-text("July 2019")'); pg.wait_for_selector("#ph-grid .ph-tile", timeout=10000)
        check(len(pg.query_selector_all("#ph-grid .ph-tile")) >= 3, "the month page lists its photos")
        pg.screenshot(path=str(Path(TMP) / "month.png"))
        html = pg.content()
        check("40.5" not in html and "111.9" not in html, "no coordinates anywhere in the page")
        # Scan stays in Settings → Libraries; there is no separate Who can see control
        pg.goto(BASE + "/#/settings/libraries"); pg.wait_for_selector("tr:has-text('Family Photos') [data-scan]", timeout=10000)
        row = pg.locator("tr:has-text('Family Photos')")
        check(row.locator("[data-scan]").count() == 1 and row.locator("[data-ph-access]").count() == 0,
              "Family Photos row has Scan and no Who can see button")
        check(pg.locator("[data-ph-access]").count() == 0, "no Who can see button in Settings")
        pg.screenshot(path=str(Path(TMP) / "settings-libraries-photos.png"))
        # Share the photo library from Settings → Users, in the same picker as movies and music
        pg.goto(BASE + "/#/settings/users"); pg.wait_for_selector("tr:has-text('viewer2110w')", timeout=10000)
        pg.locator("tr:has-text('viewer2110w') [data-edit]").click()
        pg.wait_for_selector("#eu-libs [data-all]", timeout=10000)
        check(pg.is_checked("#eu-libs [data-all]"), "viewer still has All libraries")
        photo_box = pg.locator('#eu-libs [data-kind="photos"][data-lib]')
        check(photo_box.count() == 1 and not photo_box.is_checked() and photo_box.is_enabled(),
              "Family Photos is in the picker, off, and still clickable with All libraries on")
        pg.screenshot(path=str(Path(TMP) / "settings-users-libs.png"))
        photo_box.check(); pg.click("#eu-save"); pg.wait_for_selector("#toast:has-text('Saved')", timeout=10000)
        acc = req("/api/photos/%d/access" % lid, ta)["users"]
        check([u for u in acc if u["id"] == viewer_id][0]["granted"], "Save shares the library with the viewer")
        # Add library: Photos + fallback field only for photos
        pg.goto(BASE + "/#/settings/libraries"); pg.wait_for_timeout(800)
        pg.evaluate("() => { const b = [...document.querySelectorAll('button')].find(x => /Add library/.test(x.textContent)); if (b) b.click(); }")
        pg.wait_for_selector("#al-kind", timeout=10000)
        fb_hidden = pg.eval_on_selector("#al-fb", "e => e.closest('div.al-fb').hidden")
        pg.click('#al-kind button[data-k="photos"]')
        fb_shown = pg.eval_on_selector("#al-fb", "e => !e.closest('div.al-fb').hidden")
        nm = pg.input_value("#al-name")
        check(fb_hidden and fb_shown and nm == "Photos", "Add library: Photos type shows the fallback field and names it Photos (%s %s %r)" % (fb_hidden, fb_shown, nm))
        pg.click('#al-kind button[data-k="movies"]')
        check(pg.eval_on_selector("#al-fb", "e => e.closest('div.al-fb').hidden"), "the fallback field hides again for Movies")
        check(not errs, "no JavaScript errors (admin) %s" % errs[:3])

        # ------------------------------------------------ viewer (now shared)
        pv, errs2 = page_for(tv)
        pv.wait_for_selector('#navlibs a[data-nav="lib%d"]' % lid, state="attached", timeout=15000)
        pv.goto(BASE + "/#/library/%d/albums/Phone" % lid); pv.wait_for_selector("#ph-grid .ph-tile", timeout=10000)
        check(not pv.query_selector("#ph-access") and not pv.query_selector("#ph-scan") and not pv.query_selector("[data-ph-access]"),
              "viewer: no admin buttons on the Photos screen")
        pv.goto(BASE + "/#/settings"); pv.wait_for_timeout(800)
        tabs = pv.eval_on_selector_all(".set-tabs button", "els => els.map(e => e.textContent)")
        check("Libraries" not in tabs and "Scans" not in tabs, "viewer does not get admin Settings tabs (%s)" % tabs)
        pv.goto(BASE + "/#/library/%d/albums/Phone" % lid); pv.wait_for_selector("#ph-grid .ph-tile", timeout=10000)
        pv.click("#ph-grid .ph-tile >> nth=0"); pv.wait_for_selector("#phbox", timeout=10000)
        pv.keyboard.press("i"); pv.wait_for_selector("#phbox .ph-detail:not([hidden]) >> text=Taken", timeout=10000)
        det = pv.inner_text("#phbox .ph-detail")
        check("Location" not in det and "Download original" not in det, "viewer details: no location line, no original")
        check(not errs2, "no JavaScript errors (viewer) %s" % errs2[:3])

        # ------------------------------------------------ TV mode: D-pad + Back
        pt, errs3 = page_for(ta, tvmode=True, viewport={"width": 1920, "height": 1080})
        pt.wait_for_function("() => document.documentElement.classList.contains('tv-mode')", timeout=15000)
        pt.goto(BASE + "/#/library/%d/albums/2019%%20Trip%%2FDay%%201" % lid); pt.wait_for_selector("#ph-slide", timeout=10000)
        pt.click("#ph-slide"); pt.wait_for_selector("#phbox.playing img.ph-media", timeout=10000)
        src = pt.get_attribute("#phbox img.ph-media", "src") or ""
        check(src.endswith("/tv"), "TV mode uses the 1920px /tv image (%s)" % src)
        pt.keyboard.press("ArrowRight"); pt.wait_for_function("() => document.querySelector('#phbox .ph-info').textContent.includes('2 of')")
        check("#/library/%d/albums" % lid in pt.url, "D-pad right moves the slideshow, not the page focus")
        pt.evaluate("() => window.__msTvBack()")
        check(pt.evaluate("() => !document.getElementById('phbox')") and "/albums/" in pt.url, "TV Back closes the slideshow and stays on the album")
        check(not errs3, "no JavaScript errors (TV) %s" % errs3[:3])
        br.close()
        print("screenshots:", TMP)


if __name__ == "__main__":
    main()
