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
import urllib.error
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
# Casino has a keyframe every second, so a remux plan can be made for it (2.7.3 remux test)
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "20", "-c:v", "libx264", "-preset", "ultrafast", "-g", "24",
                "-c:a", "aac", "-movflags", "+faststart", str(media / "casino.mp4")], check=True)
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
# 2.7.5: Casino has an English sidecar subtitle file and a (fake) PGS track, to check captions on a shared title
(media / "casino.en.srt").write_text("1\n00:00:00,500 --> 00:00:19,000\nHello shared captions\n\n", encoding="utf-8")
with db.tx() as c:
    c.execute("UPDATE items SET external_subs=?, subtitle_streams=? WHERE title='Casino'",
              (json.dumps([{"label": "English", "file": "casino.en.srt"}]),
               json.dumps([{"index": 3, "lang": "eng", "codec": "hdmv_pgs_subtitle", "text": False, "title": "English (SDH)"}])))
with db.tx() as c:
    c.execute("INSERT INTO people(id, name) VALUES(1,'Al Pacino'),(2,'Robert De Niro'),(3,'Michael Mann')")
    c.execute("INSERT INTO movie_cast(tmdb_id, person_id, character, ord) VALUES(949,1,'Vincent Hanna',0),(949,2,'Neil McCauley',1)")
    c.execute("INSERT INTO movie_crew(tmdb_id, person_id, job) VALUES(949,3,'director')")
    c.execute("INSERT INTO movie_recs(tmdb_id, rec_id, rank) VALUES(949,524,0)")
    # 2.7.2: Al Pacino has a cached photo (no TMDB needed); Robert De Niro has none
    from app import config as _cfg
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x336699:s=64x96", "-frames:v", "1",
                    str(_cfg.THUMB_DIR / ("a" * 40 + ".jpg"))], check=True)
    c.execute("UPDATE people SET profile_path='/pacino.jpg', photo=? WHERE id=1", ("a" * 40 + ".jpg",))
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
from app import auth, db, keys, server, settings, fed
fed.check_link_url = lambda u: fed.check_peer_url(u, typed_by_admin=True)   # test servers talk plain http on 127.0.0.1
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
    ctx = br.new_context(viewport={"width": 1280, "height": 900}, screen={"width": 3840, "height": 2160})   # 2.7.4: the quality list follows the screen, so this one is a 4K desktop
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
    # 2.7.2: a shared title has nothing left for the "..." menu, so the button is not shown (2.7.1 showed an empty box)
    check(page.locator("#more").count() == 0 and page.locator("#more-menu").count() == 0,
          "a shared title shows no empty '...' menu")
    check(page.locator("#watched").count() == 1, "the shared title still has Mark watched")
    page.wait_for_function("document.querySelectorAll('.cast-strip img').length >= 1", timeout=10000)
    page.wait_for_function("(function(){var i=document.querySelector('.cast-strip img'); return i && i.complete && i.naturalWidth>0;})()", timeout=10000)
    chips = page.locator(".cast-strip .person")
    check(chips.count() == 2 and chips.nth(0).locator("img").count() == 1 and chips.nth(1).locator("img").count() == 0,
          "cast shows Al Pacino's picture, and initials for the one without a photo")
    check(page.locator(".cast-strip img").first.get_attribute("src").startswith("/api/sharing/people/"),
          "the picture comes through this server (%s)" % page.locator(".cast-strip img").first.get_attribute("src")[:50])
    try:
        urllib.request.urlopen(A + "/api/fed/people/1/photo", timeout=5)
        direct = 200
    except urllib.error.HTTPError as e:
        direct = e.code
    check(direct in (401, 403), "the sharing server will not give a cast photo to an unsigned caller (%s)" % direct)
    page.evaluate("document.querySelector('#view').scrollTo && 0")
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

    # 2.7.2: the real-world path. Between two https servers the browser talks to the sharing server directly (no relay),
    # which is a cross-origin request. 2.7.1 asked hls.js for credentialed requests, the sharing server answers with
    # "Access-Control-Allow-Origin: *", so the browser refused every playlist ("Network error, retrying").
    print("recipient server: direct (not relayed) playback, a cross-origin stream")
    import sqlite3
    cx = sqlite3.connect(TMP + "/data-b/media-server.db")
    cx.execute("UPDATE peers SET proxy=0")
    cx.commit(); cx.close()
    pre_reqs = len(reqs)
    segs_ok = []
    page.on("response", lambda r: segs_ok.append(r.url) if (r.status == 200 and r.url.startswith(A + "/api/fed/play/") and ".ts" in r.url) else None)
    page.goto(B + "/#/item/%d" % heat["id"])
    page.wait_for_selector("#play", timeout=15000)
    page.click("#play")
    page.wait_for_selector("#player:not(.hidden)", timeout=10000)
    try:
        page.wait_for_function("(function(){var v=document.querySelector('#video'); return v && (v.readyState>=2 || v.currentTime>0);})()", timeout=30000)
        played2 = True
    except Exception:
        played2 = False
    new_reqs = reqs[pre_reqs:]
    check(any(r.startswith(A + "/api/fed/play/") and r.endswith("index.m3u8") for r in new_reqs) and not any("/api/sharing/proxy/" in r for r in new_reqs),
          "this play went straight to the sharing server (no relay)")
    check(len(segs_ok) >= 1, "the browser downloaded video segments from the sharing server (%d)" % len(segs_ok))
    check(played2, "direct cross-origin playback has data (no 'Network error, retrying')")
    if not played2:
        print("    status:", page.inner_text("#pl-status")[:80] if page.locator("#pl-status").count() else "?")
        for d in dbg[-10:]:
            print("    debug:", d)
    page.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")

    # 2.7.3: the quality list on a shared title comes from what the sharing server offers for that title and grant
    # (2.7.2 and before showed a fixed 1080p / 720p / 480p list, so a 4K grant never showed a 4K or an Original option).
    print("recipient server: the quality list follows the grant (4K, original)")
    from app import hwaccel as _hw, transcode as _tc
    peer_id = db.row("SELECT id FROM peers")["id"]
    st = (media / "casino.mp4").stat()
    with db.tx() as c:
        c.execute("UPDATE items SET container='mov,mp4,m4a,3gp,3g2,mj2', pix_fmt='yuv420p', bitrate=800000, mtime=? WHERE title='Casino'", (int(st.st_mtime),))
        c.execute("UPDATE items SET vcodec='hevc', width=3840, height=2160, bitrate=18000000 WHERE title='Ran'")
    cas = dict(db.row("SELECT * FROM items WHERE title='Casino'"))
    from app import preload as _pre
    _busy, _pre.busy = _pre.busy, (lambda: False)          # the earlier play in this test would make the idle job wait
    plan = _tc.remux_bounds(cas, probe=True)
    _pre.busy = _busy
    check(bool(plan), "the sharing server has a keyframe plan for Casino (remux ready)")
    real_active = _hw.active
    _hw.active = lambda: (True, "/dev/dri/renderD128")      # pretend this server has a GPU
    grants = [{"library_id": g["library_id"]} for g in db.rows("SELECT library_id FROM peer_grants")]
    for g in grants:
        if g["library_id"] == LIB_C:
            g["max_quality"] = "original"
    api(A, "/api/sharing/peers/%d/grants" % peer_id, "PUT", {"grants": grants}, cja)
    check(db.row("SELECT max_quality FROM peer_grants WHERE library_id=?", (LIB_C,))["max_quality"] == "original", "the share to the other server now allows original quality")
    ran = next(i for i in api(B_API, "/api/libraries/%d/items" % next(l for l in api(B_API, "/api/libraries", cj=cjb) if l["id"] < 0 and l["name"] == "Classics")["id"], cj=cjb)["items"] if i["title"] == "Ran")
    pbr = api(B_API, "/api/items/%d" % ran["id"], cj=cjb)["playback"]
    check(pbr["hires"] == ["2160p", "1440p"], "the other server's details list 4K and 2K for a 4K title (%s)" % pbr["hires"])
    page.goto(B + "/#/item/%d" % ran["id"])
    page.wait_for_selector("#play", timeout=15000)
    page.click("#play")
    page.wait_for_selector("#player:not(.hidden)", timeout=10000)
    opts = page.eval_on_selector_all("#pl-quality option", "els => els.map(e => e.textContent.trim())")
    check(any("4K" in o or "2160" in o for o in opts) and any("2K" in o or "1440" in o for o in opts), "the quality list has 4K and 2K for a shared 4K title (%s)" % opts)
    page.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")

    # 2.7.4: a shared title obeys this device's limits (2.7.3 offered a phone the sharing server's whole list)
    capd = api(B_API, "/api/items/%d?disp=2340&dec=3840" % ran["id"], cj=cjb)["playback"]
    check(capd["hires"] == [] and capd["device_cap"] == "1080p", "a 2340 px display on the old rule is offered no 2K / 4K of a shared title (%s %s)" % (capd["hires"], capd["device_cap"]))
    softd = api(B_API, "/api/items/%d?disp=2340&dec=3840&soft=1" % ran["id"], cj=cjb)["playback"]
    check(softd["hires"] == ["1440p"] and softd["device_cap"] == "1440p", "a phone panel is a soft limit: 2K stays, 4K goes (%s %s)" % (softd["hires"], softd["device_cap"]))
    MOCK = ("(function(){var o=MediaSource.isTypeSupported.bind(MediaSource);MediaSource.isTypeSupported=function(t){return /hvc1|hev1/.test(t)?true:o(t)};"
            "navigator.mediaCapabilities={decodingInfo:function(){return Promise.resolve({supported:true,smooth:true,powerEfficient:true})}};})()")
    phone = br.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2.625, is_mobile=True, has_touch=True,
                           user_agent="Mozilla/5.0 (Linux; Android 14; SM-S928B Build/UP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.0.0 Mobile Safari/537.36")
    phone.add_init_script(MOCK)
    pp = phone.new_page()
    login(pp, B)

    def ph_profiles(n0):
        return [r["profile"] for r in db.rows("SELECT profile FROM peer_streams WHERE rowid>? ORDER BY rowid", (n0,))]

    def ph_open():
        pp.goto(B + "/#/item/%d" % ran["id"])
        pp.wait_for_selector("#play", timeout=15000)
        pp.click("#play")
        pp.wait_for_selector("#player:not(.hidden)", timeout=10000)
        return pp.eval_on_selector_all("#pl-quality option", "els => els.map(e => e.value)")

    def ph_pick(v, want):
        n0 = db.row("SELECT COALESCE(MAX(rowid),0) m FROM peer_streams")["m"]
        pp.evaluate("(function(){var q=document.querySelector('#pl-quality'); q.value='%s'; q.onchange();})()" % v)
        got = []
        for _ in range(40):
            got = ph_profiles(n0)
            if want in got:
                break
            time.sleep(0.25)
        return got

    vals = ph_open()
    check("1440p" in vals and not any(v.startswith("2160p") for v in vals), "the phone's list has 2K and no 4K (%s)" % vals)
    check(not any(v.endswith(".hevc") for v in vals), "in the phone app's WebView 2K is H.264, not HEVC (%s)" % vals)
    got = ph_pick("1440p", "1440p")
    check("1440p" in got and not any(g.startswith("2160p") for g in got), "picking 2K on the phone asks the sharing server for 1440p H.264 (%s)" % got)
    pp.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")
    pp.evaluate("localStorage.setItem('hevcWebView','on')")
    vals = ph_open()
    check("1440p.hevc" in vals and not any(v.startswith("2160p") for v in vals), "with hevcWebView=on the phone is offered 2K HEVC (%s)" % vals)
    got = ph_pick("1440p.hevc", "1440p.hevc")
    check("1440p.hevc" in got, "... and the sharing server gives 2K HEVC (%s)" % got)
    # a 4K HEVC request from this phone is held to 2K by the viewing server before the sharing server sees it
    n0 = db.row("SELECT COALESCE(MAX(rowid),0) m FROM peer_streams")["m"]
    pp.evaluate("fetch('/api/items/%d/hls/2160p.hevc/index.m3u8?audio=0&disp=2340&dec=3840&soft=1&start=0').then(r=>r.status)" % ran["id"])
    got = []
    for _ in range(20):
        got = ph_profiles(n0)
        if got:
            break
        time.sleep(0.25)
    check(got and "2160p.hevc" not in got and "2160p" not in got and "1440p.hevc" in got, "a 4K HEVC request from the phone becomes 2K HEVC (%s)" % got)
    pp.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")
    phone.close()
    _hw.active = real_active
    cas_b = next(i for i in api(B_API, "/api/libraries/%d/items" % mv["id"], cj=cjb)["items"] if i["title"] == "Casino")
    pbc = api(B_API, "/api/items/%d" % cas_b["id"], cj=cjb)["playback"]
    check(pbc["remux"] is True and pbc["remux_codec"] == "h264" and not pbc["hires"], "a web-playable film that fits the grant offers Original (remux), no 4K (%s)" % {k: pbc[k] for k in ("remux", "hires")})
    page.goto(B + "/#/item/%d" % cas_b["id"])
    page.wait_for_selector("#play", timeout=15000)
    segs3 = []
    page.on("response", lambda r: segs3.append(r.url) if (r.status == 200 and ("/api/fed/play/" in r.url or "/api/sharing/proxy/" in r.url) and (".ts" in r.url or ".m4s" in r.url or "init.mp4" in r.url)) else None)
    page.click("#play")
    page.wait_for_selector("#player:not(.hidden)", timeout=10000)
    opts = page.eval_on_selector_all("#pl-quality option", "els => els.map(e => e.textContent.trim())")
    check(any("remux" in o.lower() for o in opts), "the quality list has Original (remux) for a shared title (%s)" % opts)
    try:
        page.wait_for_function("(function(){var v=document.querySelector('#video'); return v && (v.readyState>=2 || v.currentTime>0);})()", timeout=30000)
        rp = True
    except Exception:
        rp = False
    prof = db.row("SELECT profile FROM peer_streams WHERE item_id=? ORDER BY started_at DESC LIMIT 1", (cas["id"],))
    check(rp and prof and prof["profile"] == "remux", "the shared title plays as a remux, the video is not re-encoded (%s)" % (prof["profile"] if prof else None))
    check(len(segs3) >= 1, "the remux's segments came from the sharing server (%d)" % len(segs3))
    page.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")

    # 2.7.3: the player overlay on a shared title names the sharing server and shows ITS encoder, not this server's
    page.goto(B + "/#/item/%d" % cas_b["id"])
    page.wait_for_selector("#play", timeout=15000)
    page.click("#play")
    page.wait_for_selector("#player:not(.hidden)", timeout=10000)
    try:
        page.wait_for_function("(function(){var v=document.querySelector('#video'); return v && (v.readyState>=2 || v.currentTime>0);})()", timeout=30000)
        page.wait_for_function("(function(){var e=document.querySelector('#pl-ss'); return e && /Shared from/.test(e.textContent) && /Copy/.test(e.textContent);})()", timeout=20000)
        ov = True
    except Exception:
        ov = False
    txt = page.evaluate("document.querySelector('#pl-ss') ? document.querySelector('#pl-ss').textContent.replace(/\\s+/g,' ') : ''")
    check(ov, "the overlay says it is shared and shows the sharing server's encoder (%s)" % txt[:110])
    check("North" in txt and "Remux" in txt and "no re-encode" in txt, "it names the sharing server (North), Remux, and no re-encode")
    api_st = page.evaluate("fetch('/api/sharing/stream-status/%d').then(r => r.json())" % cas_b["id"])
    check(api_st.get("peer_name") == "North" and (api_st.get("remote") or {}).get("mode") == "remux" and (api_st["remote"].get("encoder") == "copy"),
          "the status answer carries the sharing server's report (%s)" % {k: (api_st.get("remote") or {}).get(k) for k in ("server", "mode", "encoder")})
    time.sleep(7)                                                    # the 20 s clip must keep playing as a remux (no fallback)
    still = page.evaluate("[document.getElementById('pl-quality').value, document.getElementById('toast').textContent, document.getElementById('video').currentTime]")
    check(still[0] == "remux" and "Switching" not in still[1] and still[2] > 3, "the shared remux keeps playing past the first segments (%s)" % still)
    # 2.7.5: captions on a shared title: the menu lists the sharing server's tracks, a text track shows its cues, the file
    # comes through this server (the browser never asks the other server), and a picked image track is burned in
    sopts = page.eval_on_selector_all("#pl-subs option", "els => els.map(e => [e.value, e.textContent.trim()])")
    check(["e0", "English"] in sopts and ["s3", "English (SDH) (PGS)"] in sopts, "the Subtitles menu of a shared title lists the sharing server's tracks (%s)" % sopts)
    page.evaluate("(function(){var q=document.querySelector('#pl-subs'); q.value='e0'; q.onchange();})()")
    try:
        page.wait_for_function("(function(){var c=document.querySelector('#pl-cues'); return c && c.innerText.indexOf('Hello shared captions')>=0;})()", timeout=20000)
        cue_ok = True
    except Exception:
        cue_ok = False
    check(cue_ok, "the subtitle text appears over the shared video")
    sub_reqs = [u for u in reqs if "/subs/" in u]
    check(sub_reqs and all(u.startswith(B + "/api/items/-") for u in sub_reqs), "the browser asked only this server for the captions (%s)" % sub_reqs[:2])
    check(any(f.name.endswith("-casino-e0.vtt") or f.name.endswith("-e0.vtt") for f in Path(TMP + "/data-b/peer-subs").glob("*.vtt")), "the track is kept on this server (data/peer-subs)")
    ri_cas = cas_b["id"]
    body = page.evaluate("fetch('/api/items/%d/hls/1080p/index.m3u8?burn=3&audio=0').then(r => r.text())" % ri_cas)
    m_tok = re.search(r"/api/(?:fed/play|sharing/proxy)/([A-Za-z0-9_\-\.]+)/", body)
    tk_burn = fed.get_ticket(m_tok.group(1))["burn"] if m_tok else None
    check(tk_burn == 3, "picking the image track asks the sharing server to burn it in (ticket burn=%s)" % tk_burn)
    # 2.7.5: pinch to fill / fit works on a shared title, with the captions and the shared status overlay showing; the pinch
    # target is the layer on top, and the app says what the pinch did (a picture that already fits looks unchanged)
    PINCH = """(function(a0, a1){
      var t = document.getElementById('pl-tap'), r = t.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      var top = document.elementFromPoint(cx, cy), hit = top && top.id;
      function mk(id, x){ return new Touch({identifier: id, target: t, clientX: x, clientY: cy}); }
      function ev(type, list, ch){ t.dispatchEvent(new TouchEvent(type, {touches: list, targetTouches: list, changedTouches: ch, bubbles: true, cancelable: true})); }
      var A = mk(1, cx - a0), B = mk(2, cx + a0); ev('touchstart', [A, B], [B]);
      A = mk(1, cx - a1); B = mk(2, cx + a1); ev('touchmove', [A, B], [A, B]); ev('touchend', [], [A, B]);
      return [hit, document.getElementById('player').classList.contains('fit-fill'), document.getElementById('toast').textContent];
    })"""
    page.evaluate("localStorage.setItem('pl-videofit','fit')")
    page.evaluate("document.getElementById('player').classList.remove('fit-fill')")
    out = page.evaluate(PINCH + "(50, 150)")
    check(out[0] == "pl-tap" and out[1] is True, "pinch out fills the screen on a shared title (touch target %s, fill %s)" % (out[0], out[1]))
    check(re.search(r"Fill|already fills", out[2]) is not None, "the app says what the pinch did (%s)" % out[2])
    time.sleep(0.6)
    out = page.evaluate(PINCH + "(150, 50)")
    check(out[1] is False, "pinch in fits the picture again")
    # 2.7.4: a stall is reported to the admin (the title, the quality, the numbers)
    page.evaluate("document.getElementById('video').dispatchEvent(new Event('waiting'))")
    time.sleep(1.4)
    page.evaluate("document.getElementById('video').dispatchEvent(new Event('playing'))")
    page.evaluate("document.querySelector('#pl-close') && document.querySelector('#pl-close').click()")
    rep = []
    for _ in range(20):
        rep = api(B_API, "/api/playback/reports", cj=cjb)["reports"]
        if rep:
            break
        time.sleep(0.5)
    check(bool(rep) and rep[0]["title"].startswith("Casino") and rep[0]["stalls"] >= 1 and rep[0]["shared"] is True and rep[0]["mode"] == "remux",
          "the stall was reported with the title, quality and numbers (%s)" % ({k: rep[0].get(k) for k in ("title", "mode", "stalls", "stall_s", "shared", "reason")} if rep else None))
    check(bool(rep) and rep[0]["device"]["kind"] == "desktop" and rep[0]["user"] == "admin" and "ticket" not in json.dumps(rep[0]), "the report names the device class and the person, no ticket")
    page.goto(B + "/#/settings/system")
    page.wait_for_function("document.body.innerText.indexOf('Playback problems') >= 0", timeout=10000)
    check("Casino" in page.inner_text("#view"), "Settings > System lists the stall for admins")

    # the same remux through this server's relay (a plain-http partner): the fMP4 init segment must resolve there too
    cx = sqlite3.connect(TMP + "/data-b/media-server.db")
    cx.execute("UPDATE peers SET proxy=1")
    cx.commit(); cx.close()
    n_before = len(segs3)
    page.goto(B + "/#/item/%d" % cas_b["id"])
    page.wait_for_selector("#play", timeout=15000)
    page.click("#play")
    page.wait_for_selector("#player:not(.hidden)", timeout=10000)
    try:
        page.wait_for_function("(function(){var v=document.querySelector('#video'); return v && (v.readyState>=2 || v.currentTime>0);})()", timeout=30000)
        rp2 = True
    except Exception:
        rp2 = False
    check(rp2 and any("/api/sharing/proxy/" in u for u in segs3[n_before:]), "the remux also plays through the relay (%d relayed requests)" % len([u for u in segs3[n_before:] if "/api/sharing/proxy/" in u]))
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
    local_heat = db.row("SELECT id FROM items WHERE title='Heat'")["id"]
    page.goto(A + "/#/item/%d" % local_heat)
    page.wait_for_selector("#more", timeout=15000)
    page.click("#more")
    check(page.is_visible("#more-menu") and page.locator("#more-menu .mi").count() >= 1 and "File info" in page.text_content("#more-menu"),
          "an own title still has its '...' menu with items (%s)" % page.text_content("#more-menu").replace("\n", " | ")[:80])
    page.keyboard.press("Escape")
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
    # 2.7.3: Add a shared library from a pasted link. Accept used to send the address but no code ("Paste the share link ...").
    print("sharing server: Add a shared library by pasting a link, then Accept")
    from app import fed as _fed
    _fed.check_link_url = lambda u: _fed.check_peer_url(u, typed_by_admin=True)     # the test servers use plain http
    lib_b = next(l for l in api(B_API, "/api/libraries", cj=cjb) if l["id"] > 0 and l["name"] == "Harbor Films")
    mk = api(B_API, "/api/sharing/codes", "POST", {"libraries": [lib_b["id"]], "perms": "stream", "max_quality": "original"}, cjb)
    check("/#/share/" in mk["link"], "the other server made a link (%s)" % mk["link"][:50])
    page.goto(A + "/#/settings/sharing")
    page.wait_for_selector("#share-add", timeout=10000)
    page.click("#share-add")
    page.fill("#share-in-link", mk["link"])
    page.click("#share-preview")
    page.wait_for_selector("#share-confirm", timeout=10000)
    check("Harbor" in page.inner_text("#share-prev") and "Harbor Films" in page.inner_text("#share-prev"), "Continue shows who is sharing what (%s)" % page.inner_text("#share-prev").replace("\n", " ")[:80])
    page.click("#share-confirm")
    try:
        page.wait_for_function("document.body.innerText.includes('syncing titles')", timeout=10000)
        added = True
    except Exception:
        added = False
    check(added, "Accept adds the library and shows a confirmation (no 'Paste the share link' error)")
    check(db.row("SELECT COUNT(*) n FROM peers WHERE status='active' AND name='Harbor'")["n"] >= 1, "this server now has the other server as a partner")
    toasts = page.inner_text("body")
    check("Paste the share link" not in toasts, "no error toast")
    # the Create-link panel: Copy link sits beside the link, with a gap (it used to touch the field)
    page.reload()
    page.wait_for_selector("#share-make", timeout=10000)
    page.click("#share-make")
    page.wait_for_selector("input[name=slib]")
    qopts = page.eval_on_selector_all("#share-q option", "els => els.map(e => e.value)")
    check("original" in qopts, "the share link dialog can allow Original / 4K (%s)" % qopts)
    page.check("input[name=slib]")
    page.select_option("#share-q", "original")
    page.click("#share-go")
    page.wait_for_selector("#share-copy", timeout=10000)
    lb = page.evaluate("(function(){var a=document.querySelector('#share-link').getBoundingClientRect(), b=document.querySelector('#share-copy').getBoundingClientRect(); return [a.right, b.left, a.top, b.top, a.height, b.height];})()")
    check(lb[1] - lb[0] >= 6 and abs(lb[2] - lb[3]) < 20, "Copy link is beside the field with a gap (%s px)" % round(lb[1] - lb[0]))
    page.screenshot(path=str(SHOTS / "share-link.png"))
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
