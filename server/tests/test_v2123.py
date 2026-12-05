"""2.12.3: Getting started dropdown matches the Server status panel.

Checks (headless Chrome, desktop 1440 and phone 390) that the menu reuses Server status chrome and
structure: same background/border/radius/shadow, .ss-h header ("Getting started" / "N of 8 done"),
.ss-sub section label, .ss-foot footer ("Full guide · Hide guide"), 340px width, 8px drop, 820px
phone sheet, accent-colored ticks. 2.12.2 behaviour (closed by default, Hide guide) still holds.
Synthetic titles and fake logins only.

    SG_SHOTS=/some/dir python3 tests/test_v2123.py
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
TMP = tempfile.mkdtemp(prefix="ms-v2123-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_HTTPS", None)
os.environ.pop("MS_HTTPS_PORT", None)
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
        pg.screenshot(path=str(SHOTS / name))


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
        subprocess.run(F + ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24", "-f", "lavfi", "-i",
                            "sine=frequency=440:sample_rate=48000", "-t", "2",
                            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                            str(d / (name + ".mp4"))], check=True)


MEASURE = """() => {
  const g = document.querySelector('#gs-menu'), s = document.querySelector('#ss-panel');
  const top = document.querySelector('.top');
  const btn = document.querySelector('#gs-btn'), pill = document.querySelector('#ss-pill');
  if (!g || !s || !top || !btn || !pill) return {ok:false};
  const cg = getComputedStyle(g), cs = getComputedStyle(s);
  const gb = g.getBoundingClientRect(), sb = s.getBoundingClientRect(), tb = top.getBoundingClientRect();
  const tick = g.querySelector('.gs-row.done .gs-tick');
  const tc = tick ? getComputedStyle(tick) : null;
  const rgb = (c) => (c||'').replace(/\\s/g,'');
  return {
    ok: true,
    gRadius: cg.borderRadius, sRadius: cs.borderRadius,
    gWidth: Math.round(gb.width), sWidth: Math.round(sb.width),
    gPad: cg.padding, sPad: cs.padding,
    gFont: cg.fontSize, sFont: cs.fontSize,
    gZ: cg.zIndex, sZ: cs.zIndex,
    gBg: cg.backgroundImage.slice(0, 120), sBg: cs.backgroundImage.slice(0, 120),
    gBorder: cg.borderTopColor, sBorder: cs.borderTopColor,
    header: !!g.querySelector('.ss-h'),
    title: (g.querySelector('.ss-h b')||{}).textContent || '',
    meta: (document.querySelector('#gs-prog')||{}).textContent || '',
    sub: (g.querySelector('.ss-sub')||{}).textContent || '',
    foot: ((g.querySelector('.ss-foot')||{}).innerText || '').replace(/\\s+/g,' ').trim(),
    footClass: (g.querySelector('.ss-foot')||{}).className || '',
    gGap: Math.round(gb.top - btn.getBoundingClientRect().bottom),
    sGap: Math.round(sb.top - pill.getBoundingClientRect().bottom),
    gLeft: Math.round(gb.left), gRight: Math.round(gb.right),
    gTop: Math.round(gb.top), gBottom: Math.round(gb.bottom),
    vw: innerWidth, vh: innerHeight,
    pos: cg.position, sPos: cs.position,
    tickBg: tc ? rgb(tc.backgroundColor) : '',
    tickBorder: tc ? rgb(tc.borderTopColor) : '',
    hideIsBtn: !g.querySelector('#gs-hide.btn'),
  };
}"""


def main():
    movies = Path(TMP) / "media" / "movies"
    make_media(movies)
    db.migrate()
    uid = auth.create_user("setup-admin", "Fake-Pass-2123", is_admin=True, must_change=False)
    log = open(Path(TMP) / "server.log", "w")
    srv = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
        cwd=str(ROOT), env=dict(os.environ), stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=2); break
            except Exception:
                time.sleep(0.2)
        tok = auth.new_session(uid)
        req("/api/libraries", tok, "POST", {"name": "Movies", "kind": "movies", "source": {"type": "local", "path": str(movies)}})
        # wait until the scan has titles so the guide reads "3 of 8"
        for _ in range(80):
            libs = req("/api/libraries", tok)
            rows = libs if isinstance(libs, list) else (libs.get("libraries") or libs.get("items") or [])
            items = 0
            for l in rows:
                if isinstance(l, dict):
                    items += int(l.get("item_count") or l.get("items") or 0)
            if items >= 3:
                break
            time.sleep(0.25)
        run()
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:
            srv.kill()
        log.close()
    srv_log = open(Path(TMP) / "server.log").read()
    check("Traceback" not in srv_log or "LAN discovery" in srv_log, "no unexpected traceback in the server log")
    if fails:
        print(srv_log[-4000:])
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)


def run():
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
        ctx = br.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        pg.goto(BASE + "/", wait_until="domcontentloaded")
        pg.wait_for_selector("#loginf", timeout=20000)
        pg.fill("#lu", "setup-admin"); pg.fill("#lp", "Fake-Pass-2123")
        pg.click("#loginf button[type=submit]")
        pg.wait_for_selector("#gs-btn", timeout=20000)
        pg.wait_for_function("() => document.querySelector('#gs-n') && document.querySelector('#gs-n').textContent.includes('of 8')", timeout=20000)
        check(pg.is_hidden("#gs-menu") and pg.get_attribute("#gs-btn", "aria-expanded") == "false", "closed by default")
        check("Getting started" in pg.inner_text("#gs-btn"), "the top-bar button is still there")
        # wait for server status pill
        pg.wait_for_selector("#ss-pill", timeout=15000)
        pg.wait_for_function("() => (document.querySelector('#ss-pill')||{}).innerText && document.querySelector('#ss-pill').innerText.length > 3", timeout=10000)

        # Open Server status first, then Getting started: a click outside #gs-wrap closes the guide
        # (same as 2.12.2), so the other order would hide the menu we want to measure.
        pg.click("#ss-pill")
        pg.wait_for_selector("#ss-panel:not(.hidden)", timeout=5000)
        pg.click("#gs-btn")
        pg.wait_for_selector("#gs-menu:not(.hidden)", timeout=5000)
        # status panel fills in on open
        pg.wait_for_function("() => (document.querySelector('#ss-panel .ss-h')||{}).innerText", timeout=5000)
        time.sleep(0.3)
        m = pg.evaluate(MEASURE)
        check(m.get("ok"), "both panels are in the DOM")
        check(m.get("header") and m.get("title") == "Getting started", "header uses .ss-h with title Getting started (%s)" % m.get("title"))
        check("of 8 done" in (m.get("meta") or ""), "muted meta is 'N of 8 done' (%s)" % m.get("meta"))
        check((m.get("sub") or "").strip() == "Steps", "section label uses .ss-sub 'Steps'")
        check(m.get("foot") == "Full guide · Hide guide", "footer is the .ss-foot line 'Full guide · Hide guide' (%s)" % m.get("foot"))
        check("ss-foot" in (m.get("footClass") or "") and m.get("hideIsBtn"), "Hide guide is a footer link, not a .btn")
        check(m.get("gRadius") == m.get("sRadius"), "same border-radius (%s vs %s)" % (m.get("gRadius"), m.get("sRadius")))
        check(m.get("gWidth") == 340 and m.get("sWidth") == 340, "both panels are 340px wide (gs %s, ss %s)" % (m.get("gWidth"), m.get("sWidth")))
        check(m.get("gPad") == m.get("sPad"), "same padding (%s)" % m.get("gPad"))
        check(m.get("gFont") == m.get("sFont") == "13px", "same 13px type")
        check(m.get("gZ") == m.get("sZ"), "same z-index (%s)" % m.get("gZ"))
        check(m.get("gBg") and m.get("gBg") == m.get("sBg"), "same panel background")
        check(m.get("gBorder") == m.get("sBorder"), "same border color")
        check(abs((m.get("gGap") or 0) - 8) <= 2 and abs((m.get("sGap") or 0) - 8) <= 2,
              "both drop 8px below their button (gs %s, ss %s)" % (m.get("gGap"), m.get("sGap")))
        # accent, not the old green #3fb950
        tick = m.get("tickBg") or ""
        check("63,185,80" not in tick and "3fb950" not in tick.lower(), "done ticks are not the old green (%s)" % tick)
        check("132,36,234" in tick or "150,55,250" in tick or "176,124,255" in tick,
              "done ticks use the panel accent (%s)" % tick)
        shot(pg, "01-desktop-both-open.png")

        # hide still works
        pg.click("#gs-hide")
        check(pg.locator("#gs-wrap:visible").count() == 0, "Hide guide still removes the button")
        # bring it back so later checks can use it
        pg.goto(BASE + "/#/settings/system")
        pg.wait_for_selector("#sg-open", timeout=15000)
        pg.click("#sg-open")
        pg.wait_for_selector("#gs-menu:not(.hidden)", timeout=5000)
        pg.keyboard.press("Escape")
        check(pg.is_hidden("#gs-menu"), "Escape still closes it")

        # phone sheet matches server status
        mp = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mp.add_cookies(ctx.cookies())
        ph = mp.new_page()
        ph.goto(BASE + "/#/home")
        ph.wait_for_selector("#gs-btn", timeout=15000)
        ph.evaluate("() => { const k = Object.keys(localStorage).find(k => k.startsWith('mx_setup_guide')); const o = JSON.parse(localStorage.getItem(k) || '{}'); o.dismissed = false; localStorage.setItem(k, JSON.stringify(o)); }")
        ph.reload()
        ph.wait_for_selector("#gs-btn", timeout=15000)
        ph.wait_for_function("() => document.querySelector('#gs-n') && document.querySelector('#gs-n').textContent.includes('of 8')", timeout=15000)
        check(ph.is_hidden(".gs-lab") and ph.is_visible("#gs-n"), "phone: compact button (just the progress)")
        ph.click("#gs-btn")
        ph.wait_for_selector("#gs-menu:not(.hidden)")
        time.sleep(0.2)
        r = ph.evaluate("""() => {
          const m = document.querySelector('#gs-menu').getBoundingClientRect();
          const cs = getComputedStyle(document.querySelector('#gs-menu'));
          return {left: Math.round(m.left), right: Math.round(m.right), top: Math.round(m.top),
                  bottom: Math.round(m.bottom), w: innerWidth, h: innerHeight, pos: cs.position,
                  radius: cs.borderRadius};
        }""")
        check(r["pos"] == "fixed" and r["left"] == 10 and r["right"] == r["w"] - 10 and abs(r["top"] - 58) <= 2,
              "phone: same sheet as Server status (fixed, 10px sides, top 58px) (%s)" % r)
        check(r["bottom"] <= r["h"] and r["left"] >= 0, "phone: the menu fits the screen")
        over = ph.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, "no sideways scroll at phone width (%s px over)" % over)
        shot(ph, "02-phone-gs-open.png")
        ph.keyboard.press("Escape")
        # Server status sheet, for the side-by-side comparison set
        if ph.locator("#ss-pill").count() and ph.is_visible("#ss-pill"):
            ph.click("#ss-pill")
            ph.wait_for_selector("#ss-panel:not(.hidden)", timeout=8000)
            time.sleep(0.2)
            sr = ph.evaluate("""() => {
              const m = document.querySelector('#ss-panel').getBoundingClientRect();
              const cs = getComputedStyle(document.querySelector('#ss-panel'));
              return {left: Math.round(m.left), right: Math.round(m.right), top: Math.round(m.top),
                      pos: cs.position, radius: cs.borderRadius, w: innerWidth};
            }""")
            check(sr["pos"] == "fixed" and sr["left"] == 10 and sr["right"] == sr["w"] - 10 and abs(sr["top"] - 58) <= 2,
                  "phone: Server status uses the same sheet metrics (%s)" % sr)
            check(sr["radius"] == r["radius"], "phone: same corner radius")
            shot(ph, "03-phone-ss-open.png")
        mp.close()
        br.close()


if __name__ == "__main__":
    main()
