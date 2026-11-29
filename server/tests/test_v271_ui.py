"""2.7.1 in a real browser (Playwright, headless Chromium): click Play on a SHARED movie and watch the player open (2.7.0
threw in the page and nothing happened), cast and similar on a shared title, the "..." menu without the admin match / pin / tag
items, only own libraries in the Invite dialog, Edit share, the Account page order and 3-row scroll boxes, the green dot, and
"synced" without decimals. Skips (exit 0) when Playwright is not installed.

    PYTHONPATH=<site> python3 tests/test_v271_ui.py

Made-up logins only; everything stays on 127.0.0.1 (the recipient is reached as 'localhost' so its cookies are separate).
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
from http.cookiejar import CookieJar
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

TMP = tempfile.mkdtemp(prefix="ms-v271ui-")
os.environ["MS_DATA_DIR"] = TMP + "/data-a"
os.environ["MS_SESSION_DAYS"] = "30"
from app import auth, db, fed, keys, server, settings, useractivity  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


db.migrate()
keys.ensure()
auth.create_user("admin", "TestPass14!", is_admin=True)
settings.put("server_name", "North")
now = int(time.time())
media = Path(TMP) / "media"
media.mkdir()
clip = media / "heat.mp4"
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "20", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-movflags", "+faststart", str(clip)], check=True)
(media / "casino.mp4").write_bytes(clip.read_bytes())
(media / "ran.mp4").write_bytes(clip.read_bytes())
(media / "own.mp4").write_bytes(clip.read_bytes())


def add_lib(name, items):
    with db.tx() as c:
        c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", (name, "movies", str(media), 0, now))
        lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        for title, tmdb_id, fn in items:
            c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed, tmdb_id, "
                      "meta_status, vcodec, acodec, height, width) VALUES(?,?, 'video','movie',?,?,1995,20,?,0,?,'matched','h264','aac',360,640)",
                      (lid, str(media / fn), title, title, now, tmdb_id))
    return lid


LIB_M = add_lib("Movies", [("Heat", 949, "heat.mp4"), ("Casino", 524, "casino.mp4")])
LIB_C = add_lib("Classics", [("Ran", 11645, "ran.mp4")])
with db.tx() as c:
    c.execute("INSERT INTO people(id, name) VALUES(1,'Al Pacino'),(2,'Robert De Niro'),(3,'Michael Mann')")
    c.execute("INSERT INTO movie_cast(tmdb_id, person_id, character, ord) VALUES(949,1,'Vincent Hanna',0),(949,2,'Neil McCauley',1)")
    c.execute("INSERT INTO movie_crew(tmdb_id, person_id, job) VALUES(949,3,'director')")
    c.execute("INSERT INTO movie_recs(tmdb_id, rec_id, rank) VALUES(949,524,0)")
    for tid, t in ((949, "Heat"), (524, "Casino")):
        c.execute("INSERT OR IGNORE INTO metadata(kind, tmdb_id, title, year, fetched_at) VALUES('movie',?,?,1995,?)", (tid, t, now))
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


PORT_A, PORT_B = _free_port(), _free_port()
A = "http://127.0.0.1:%d" % PORT_A
B_API = "http://127.0.0.1:%d" % PORT_B
B = "http://localhost:%d" % PORT_B
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT_A, log_level="warning"), daemon=True).start()
(Path(TMP) / "data-b").mkdir()
child_b = r"""
import os, sys, time
os.environ["MS_DATA_DIR"] = %r
sys.path.insert(0, %r)
from app import auth, db, keys, server, settings
db.migrate(); keys.ensure()
auth.create_user("admin", "TestPass14!", is_admin=True)
settings.put("server_name", "Harbor")
now = int(time.time())
with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES('Harbor Films','movies',?,0,?)", (%r, now))
    lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed) VALUES(?,?, 'video','movie','Dune','Dune',2021,20,?,0)", (lid, %r, now))
import uvicorn
uvicorn.run(server.app, host="127.0.0.1", port=%d, log_level="warning")
""" % (TMP + "/data-b", str(ROOT), str(media), str(media / "own.mp4"), PORT_B)
proc_b = subprocess.Popen([sys.executable, "-c", child_b], cwd=str(ROOT), stdout=open(TMP + "/b.log", "w"), stderr=subprocess.STDOUT)
for base in (A, B_API):
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=0.3).read()
            break
        except Exception:
            time.sleep(0.1)


def api(base, path, method="GET", data=None, cj=None):
    r = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, method=method,
                               headers={"Content-Type": "application/json"})
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj if cj is not None else CookieJar()))
    with op.open(r, timeout=30) as resp:
        return json.loads(resp.read().decode() or "null")


def login_api(base):
    cj = CookieJar()
    api(base, "/api/login", "POST", {"username": "admin", "password": "TestPass14!"}, cj)
    return cj


cja, cjb = login_api(A), login_api(B_API)
code = api(A, "/api/sharing/codes", "POST", {"libraries": [LIB_M, LIB_C], "perms": "stream"}, cja)["code"]
api(B_API, "/api/sharing/accept", "POST", {"url": A, "code": code, "confirm": True, "my_url": B_API}, cjb)
for _ in range(5):                         # more sign-ins on A so the Account page has more than 3 devices
    login_api(A)

SHOTS = Path(os.environ.get("MS_SHOTS_DIR") or (TMP + "/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)


def login(page, base):
    page.context.clear_cookies()
    page.goto(base + "/")
    page.wait_for_selector("#lu")
    page.fill("#lu", "admin")
    page.fill("#lp", "TestPass14!")
    page.click("#loginf button[type=submit]")
    page.wait_for_selector("#shell:not(.hidden)", timeout=10000)
    page.wait_for_function("document.querySelector('#whoami').textContent.length > 0", timeout=10000)


with sync_playwright() as pw:
    br = pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    ctx = br.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors, reqs = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: reqs.append(r.url))
    dbg = []
    page.on("console", lambda m: dbg.append("console %s: %s" % (m.type, m.text[:200])) if m.type in ("error", "warning") else None)
    page.on("requestfailed", lambda r: dbg.append("failed %s %s" % (r.url[:140], r.failure)))
    page.on("response", lambda r: dbg.append("resp %s %s" % (r.status, r.url[:140])) if ("m3u8" in r.url or "/fed/" in r.url or "/proxy/" in r.url or ".ts" in r.url) else None)

    print("recipient server: a shared movie")
    login(page, B)
    libs = api(B_API, "/api/libraries", cj=cjb)
    mv = next(l for l in libs if l["id"] < 0 and l["name"] == "Movies")
    heat = next(i for i in api(B_API, "/api/libraries/%d/items" % mv["id"], cj=cjb)["items"] if i["title"] == "Heat")
    page.goto(B + "/#/item/%d" % heat["id"])
    page.wait_for_selector("#play", timeout=15000)
    check("Al Pacino" in page.inner_text(".cast-strip") and "Vincent Hanna" in page.inner_text(".cast-strip"), "cast shows on a shared movie")
    check(page.locator(".cast-strip a.person").count() == 0, "cast chips do not link to person pages")
    check("Casino" in page.inner_text(".strip.sim"), "similar movies show on a shared movie")
    check("Michael Mann" in page.inner_text(".credits-line"), "director shows")
    page.click("#more")
    menu = page.text_content("#more-menu")
    check(page.locator("#more-menu .mi").count() >= 0 and all(x not in menu for x in ("Fix match", "Home rows", "+ Tag", "Artwork settings", "File info", "Download file")),
          "the ... menu hides Fix match, Home rows, + Tag, Artwork settings (menu: %s)" % menu.replace("\n", " | ")[:120])
    page.keyboard.press("Escape")
    page.screenshot(path=str(SHOTS / "shared-movie.png"))
    page.click("#play")
    try:
        page.wait_for_selector("#player:not(.hidden)", timeout=10000)
        opened = True
    except Exception:
        opened = False
    check(opened, "Play opens the player on a shared movie")
    check(not errors, "no JavaScript error when Play is clicked (%s)" % errors[:2])
    check("Heat" in page.inner_text("#pl-title"), "player title is the movie (%s)" % page.inner_text("#pl-title"))
    got = None
    for _ in range(40):
        got = db.row("SELECT COUNT(*) n FROM peer_streams")["n"] >= 1
        if got:
            break
        time.sleep(0.5)
    check(got, "the sharing server opened a stream for this viewer (a peer stream row)")
    try:
        page.wait_for_function("(function(){var v=document.querySelector('#video'); return v && (v.readyState>=2 || v.currentTime>0);})()", timeout=30000)
        played = True
    except Exception:
        played = False
    check(played, "the video has data (readyState >= 2)")
    if not played:
        for d in dbg[:12]:
            print("    debug:", d)
    page.screenshot(path=str(SHOTS / "shared-playing.png"))
    useractivity.flush()
    check(db.row("SELECT COUNT(*) n FROM activity WHERE kind='share_play'")["n"] >= 1, "the sharing server logged a share_play")
    page.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")

    print("recipient server: the dot, the Sharing page, the Invite dialog")
    page.goto(B + "/#/settings/sharing")
    page.wait_for_selector("[data-remote]", timeout=10000)
    txt = page.inner_text("[data-remote]")
    check(re.search(r"synced \d+ ?(s|min|h)", txt) is not None and not re.search(r"\d\.\d+\s?s ago", txt), "'synced' has no decimals (%s)" % re.sub(r"\s+", " ", txt)[:100])
    page.wait_for_selector("#navlibs .ldot.on", timeout=15000)
    check(page.locator("#navlibs .ldot.on").count() >= 1 and page.locator("#navlibs .ldot.off").count() == 0, "the shared server's dot is green")
    page.goto(B + "/#/settings/users")
    page.wait_for_selector("#u-invite", timeout=10000)
    page.click("#u-invite")
    page.wait_for_selector("#iv-email")
    pick = page.text_content(".lib-pick-list")
    check("Harbor Films" in pick and "Movies" not in pick and "Classics" not in pick, "Invite lists only this server's own libraries (%s)" % pick.replace("\n", " ")[:80])
    page.screenshot(path=str(SHOTS / "invite-own-libs.png"))
    page.keyboard.press("Escape")

    print("sharing server: Edit share, Account page")
    login(page, A)
    page.goto(A + "/#/settings/sharing")
    try:
        page.wait_for_selector("[data-edit]", timeout=10000)
    except Exception:
        print("DEBUG", [dict(r) for r in db.rows("SELECT id,name,status,direction,remote_state FROM peers")], [dict(r) for r in db.rows("SELECT * FROM peer_grants")])
        print("DEBUG page", page.inner_text("#view")[:400])
        page.screenshot(path=str(SHOTS / "debug-edit.png"))
        raise
    page.click("[data-edit]")
    page.wait_for_selector("#share-edit")
    check(page.locator("input[name=elib]").count() == 2 and page.locator("input[name=elib]:checked").count() == 2, "Edit shows both libraries ticked")
    page.uncheck("input[name=elib][value='%d']" % LIB_C)
    page.select_option("#se-q", "720p")
    page.screenshot(path=str(SHOTS / "edit-share.png"))
    page.click("#se-save")
    page.wait_for_function("!document.querySelector('#share-edit')", timeout=10000)
    g = db.rows("SELECT * FROM peer_grants")
    check(len(g) == 1 and g[0]["library_id"] == LIB_M and g[0]["max_quality"] == "720p", "Save changed the libraries and the quality (%s)" % [(x["library_id"], x["max_quality"]) for x in g])
    page.goto(A + "/#/settings/account")
    page.wait_for_selector(".dev-row", timeout=10000)
    page.wait_for_selector(".act-list", timeout=10000)
    heads = page.eval_on_selector_all("#view .panel h3", "els => els.map(e => e.textContent.trim())")
    check(heads[-2:] == ["Signed-in devices", "My recent activity"] or heads[-1] == "My recent activity", "devices and activity are at the bottom (%s)" % heads)
    n = page.locator(".dev-row").count()
    sc = page.evaluate("(function(){var l=document.querySelector('.dev-list'); return [l.scrollHeight, l.clientHeight, getComputedStyle(l).overflowY];})()")
    first3 = page.evaluate("(function(){var r=[...document.querySelectorAll('.dev-row')]; return r[2].getBoundingClientRect().bottom;})()")
    box_bottom = page.evaluate("document.querySelector('.dev-list').getBoundingClientRect().bottom")
    check(n >= 6 and sc[0] > sc[1] and sc[2] == "auto" and box_bottom <= first3 + 12, "3 devices show, the rest scroll in the box (%s rows, %s)" % (n, sc))
    page.screenshot(path=str(SHOTS / "account-bottom.png"), full_page=True)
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
