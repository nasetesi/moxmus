"""2.12.8: a long IPv6 address stays inside the Now playing card (Settings > Activity).

A screenshot (2026-12-07 2:38 PM MST) showed the Now playing card showed
"iPhone / iPad · Safari · 2600:880a:2711:52f0:1c82:8374:484d:da1e · 2 min" and the IPv6 address ran
past the card's right edge. 2.12.8 shortens a long IPv6 to its first 4 groups + "…" (full address in
the title tooltip), gives the cards a 320px minimum on desktop and lets long words wrap.

Checks, headless Chrome at desktop 1440 and phone 390, with 1 and with 3 cards:
- the shortened address is shown and the full address is in title=
- nothing inside a card (or activity row / signed-in device row) sticks out past its right edge
- the cards stay inside the panel, several cards in a row share the width
- IPv4 is unchanged
Made-up logins and addresses only (documentation prefix 2001:db8::/32).

    NP_SHOTS=/some/dir python3 tests/test_v2128.py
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
TMP = tempfile.mkdtemp(prefix="ms-v2128-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_HTTPS", None)
os.environ.pop("MS_HTTPS_PORT", None)
from app import auth, db  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 12, 8), "version is 2.12.8 or later (%s)" % __version__)

JS = (ROOT / "app" / "static" / "app.js").read_text()
CSS = (ROOT / "app" / "static" / "style.css").read_text()
m = re.search(r"function shortIp\(ip\) \{.*?\n\}\n", JS, re.S)
check(bool(m), "app.js has shortIp()")
check("minmax(min(100%,320px),1fr)" in CSS, "Now playing grid uses minmax(min(100%,320px),1fr)")
for where, pat in (("nowCard", r"n\.ip \? \" · \" \+ ipHtml\(n\.ip\)"),
                   ("actRow", r"e\.ip \? \" · \" \+ ipHtml\(e\.ip\)"),
                   ("deviceRows", r"s\.ip \? ipHtml\(s\.ip\) \+ \" · \"")):
    check(bool(re.search(pat, JS)), "%s shows the address through ipHtml()" % where)

node = shutil.which("node")
if node and m:
    src = m.group(0) + "\nconsole.log(JSON.stringify([shortIp('2001:db8:1234:5678:9abc:def0:1234:5678'), shortIp('192.0.2.10'), shortIp('2001:db8::1'), shortIp('::1'), shortIp('')]));"
    out = subprocess.run([node, "-e", src], capture_output=True, text=True).stdout.strip()
    got = json.loads(out) if out else None
    check(got == ["2001:db8:1234:5678\u2026", "192.0.2.10", "2001:db8::1", "::1", ""],
          "shortIp: long IPv6 -> first 4 groups + …, IPv4 / short IPv6 unchanged (%s)" % got)

try:
    from playwright.sync_api import sync_playwright
except ImportError as e:
    print("skip: Playwright is not installed (%s)" % e)
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)
if not shutil.which("google-chrome"):
    print("skip: google-chrome is not installed")
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)

SHOTS = Path(os.environ["NP_SHOTS"]) if os.environ.get("NP_SHOTS") else None
if SHOTS:
    SHOTS.mkdir(parents=True, exist_ok=True)

s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
BASE = "http://127.0.0.1:%d" % PORT
IPV6 = "2001:db8:2711:52f0:1c82:8374:484d:da1e"
SHORT = "2001:db8:2711:52f0\u2026"
IPV4 = "192.0.2.10"
NOW = int(time.time())


def np_entry(i, ip, user, title):
    return {"user_id": i, "username": user, "item": {"id": 100 + i, "title": title}, "player": "p%d" % i,
            "started": NOW - 120 - 60 * i, "idle_s": 0, "mode": "transcode", "profile": "1080p",
            "transcode": {"encoder": "vaapi", "profile": "1080p", "paused": True},
            "ip": ip, "device": "iPhone / iPad · Safari", "position": 600, "progress": 0.3}


def ev(i, ip, user):
    return {"id": i, "ts": NOW - 60 * i, "kind": "play_start", "group": "playback", "actor": user,
            "title": "Harbor Days (2019)", "device": "iPhone / iPad · Safari", "ip": ip,
            "detail": {"mode": "transcode", "quality": "1080p"}}


def sess(i, ip, dev, cur):
    return {"id": "s%d" % i, "device": dev, "ip": ip, "kind": "session", "created_at": NOW - 86400 * i,
            "last_seen": NOW - 60 * i, "expires_at": NOW + 86400, "current": cur}


OVERFLOW_JS = """(sel) => {
  const out = [];
  for (const box of document.querySelectorAll(sel)) {
    const b = box.getBoundingClientRect();
    const cs = getComputedStyle(box);
    const right = b.right - parseFloat(cs.borderRightWidth || 0);
    for (const el of box.querySelectorAll('*')) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      if (r.right > right + 0.5) out.push({box: sel, el: el.className || el.tagName, text: (el.textContent || '').slice(0, 80), over: Math.round(r.right - right)});
    }
    // text nodes of direct children: use a range to get the rendered text box
    const w = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (!n.textContent.trim()) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) if (r.right > right + 0.5) out.push({box: sel, el: '#text', text: n.textContent.slice(0, 80), over: Math.round(r.right - right)});
    }
    if (box.scrollWidth > box.clientWidth + 1) out.push({box: sel, el: 'scrollWidth', text: box.scrollWidth + ' > ' + box.clientWidth});
  }
  return out;
}"""

RECTS_JS = """() => {
  const r = (el) => { const b = el.getBoundingClientRect(); return {l: Math.round(b.left), r: Math.round(b.right), w: Math.round(b.width)}; };
  const grid = document.querySelector('#np-grid');
  const panel = grid.closest('.panel');
  return {grid: r(grid), panel: r(panel), cards: [...grid.querySelectorAll('.np-card')].map(r),
          doc: document.documentElement.scrollWidth, win: window.innerWidth};
}"""


TABS_JS = """() => {
  const rgb = (v) => { const d = document.createElement('span'); d.style.color = v; document.body.appendChild(d); const c = getComputedStyle(d).color; d.remove(); return c; };
  const root = getComputedStyle(document.documentElement);
  const bar = document.querySelector('.set-tabs');
  const tabs = [...bar.querySelectorAll('button')].map(b => {
    const cs = getComputedStyle(b);
    const ic = b.querySelector('svg.set-tab-ic');
    const lab = b.querySelector('.set-tab-l');
    const bw = ['Top','Right','Bottom','Left'].map(s => parseFloat(cs['border' + s + 'Width']) || 0);
    const bs = ['Top','Right','Bottom','Left'].map(s => cs['border' + s + 'Style']);
    const border = bw.some((w, i) => w > 0 && bs[i] !== 'none');
    const bgc = cs.backgroundColor;
    const m = bgc.match(/rgba?\(([^)]+)\)/);
    const alpha = m ? (m[1].split(',').length > 3 ? parseFloat(m[1].split(',')[3]) : 1) : 0;
    const bg = cs.backgroundImage !== 'none' || alpha > 0.01;
    const after = getComputedStyle(b, '::after');
    return {label: (lab || b).textContent.trim(), on: b.classList.contains('on'), selected: b.getAttribute('aria-selected'),
            icon: !!ic, iconLeft: !!(ic && lab && ic.getBoundingClientRect().right <= lab.getBoundingClientRect().left + 0.5),
            border, borderW: bw, bg, bgc, color: cs.color, iconColor: ic ? getComputedStyle(ic).stroke : null,
            underline: after.content !== 'none' && parseFloat(after.height) >= 2};
  });
  return {tabs, purple: rgb(root.getPropertyValue('--acc-text').trim()), muted: rgb(root.getPropertyValue('--muted').trim()),
          scrollable: bar.scrollWidth > bar.clientWidth + 1, scrollW: bar.scrollWidth, clientW: bar.clientWidth,
          docW: document.documentElement.scrollWidth, winW: window.innerWidth};
}"""


def run():
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
        for label, vp in (("desktop", {"width": 1440, "height": 900}), ("laptop", {"width": 1024, "height": 800}), ("phone", {"width": 390, "height": 844})):
            for count in (1, 3):
                ips = [IPV6, IPV4, IPV6]
                users = ["viewer-a", "viewer-b", "viewer-c"]
                titles = ["Harbor Days (2019)", "Ember Road (2021)", "North Light (2022)"]
                now = [np_entry(i + 1, ips[i], users[i], titles[i]) for i in range(count)]
                events = [ev(i + 1, ips[i % 3], users[i % 3]) for i in range(3)]
                sessions = [sess(1, IPV6, "iPhone / iPad · Safari", True), sess(2, IPV4, "Chrome on Windows", False)]
                ctx = br.new_context(viewport=vp, device_scale_factor=2 if label == "phone" else 1)
                pg = ctx.new_page()

                def route_json(substr, payload, query=None):
                    def match(url, substr=substr, query=query):
                        path = url.split("#")[0]
                        if query is None:
                            return path.split("?")[0].endswith(substr)
                        return substr + "?" in path
                    body = json.dumps(payload)

                    def handler(route, request=None, body=body):
                        route.fulfill(status=200, content_type="application/json", body=body)
                    ctx.route(match, handler)

                route_json("/api/admin/activity/now", {"now": now, "at": NOW})
                route_json("/api/admin/activity", {"events": events, "more": False, "retention_days": 90})
                route_json("/api/admin/activity/summary", {"users": [], "days": 30})
                route_json("/api/me/sessions", sessions)
                route_json("/api/me/activity", {"events": events, "more": False, "retention_days": 90})

                pg.goto(BASE + "/", wait_until="domcontentloaded")
                pg.wait_for_selector("#loginf", timeout=20000)
                pg.fill("#lu", "test-admin"); pg.fill("#lp", "Fake-Pass-2128")
                pg.click("#loginf button[type=submit]")
                pg.wait_for_selector("#gs-btn", timeout=20000)
                pg.goto(BASE + "/#/settings/activity", wait_until="domcontentloaded")
                pg.wait_for_selector("#np-grid .np-card", timeout=20000)
                pg.wait_for_timeout(400)
                tag = "%s-%dcard" % (label, count)
                n_cards = pg.locator("#np-grid .np-card").count()
                check(n_cards == count, "%s: %d Now playing card(s) rendered" % (tag, n_cards))

                ip_el = pg.locator("#np-grid .np-card").nth(0).locator(".ip-addr")
                check(ip_el.count() == 1 and ip_el.inner_text() == SHORT,
                      "%s: long IPv6 shown shortened (%r)" % (tag, ip_el.inner_text() if ip_el.count() else None))
                check(ip_el.count() == 1 and ip_el.get_attribute("title") == IPV6, "%s: full IPv6 in title tooltip" % tag)
                if count == 3:
                    v4 = pg.locator("#np-grid .np-card").nth(1).locator(".ip-addr")
                    check(v4.count() == 1 and v4.inner_text() == IPV4 and not v4.get_attribute("title"),
                          "%s: IPv4 shown in full, no tooltip" % tag)

                over = pg.evaluate(OVERFLOW_JS, "#np-grid .np-card")
                check(not over, "%s: nothing sticks out of a Now playing card %s" % (tag, over[:3] if over else ""))
                rects = pg.evaluate(RECTS_JS)
                inside = all(c["l"] >= rects["grid"]["l"] - 1 and c["r"] <= rects["grid"]["r"] + 1 for c in rects["cards"])
                check(inside, "%s: cards stay inside the grid %s" % (tag, rects))
                check(rects["doc"] <= rects["win"] + 1, "%s: no horizontal page scroll (%s/%s)" % (tag, rects["doc"], rects["win"]))
                if label != "phone":
                    check(all(c["w"] >= 320 for c in rects["cards"]), "%s: cards at least 320px wide (%s)" % (tag, [c["w"] for c in rects["cards"]]))
                if count == 3 and label != "phone":
                    tops = pg.evaluate("() => [...document.querySelectorAll('#np-grid .np-card')].map(c => Math.round(c.getBoundingClientRect().top))")
                    per_row = max(tops.count(t) for t in set(tops))
                    check(per_row >= 2, "%s: several cards share a row (%d in a row, tops %s)" % (tag, per_row, tops))
                # the mode line ("GPU Transcode · 1080p · buffered ahead") on one line when the card is wide enough
                lines = pg.evaluate("""() => [...document.querySelectorAll('#np-grid .np-card')].map(c => {
                    const h = c.querySelectorAll('.np-txt .help')[0]; const lh = parseFloat(getComputedStyle(h).lineHeight) || 17;
                    return Math.round(h.getBoundingClientRect().height / lh); })""")
                print("  info - %s: mode-line rows per card %s" % (tag, lines))

                over_act = pg.evaluate(OVERFLOW_JS, "#act-list .act-row")
                check(not over_act, "%s: activity list rows keep the address inside %s" % (tag, over_act[:3] if over_act else ""))
                act_ip = pg.locator("#act-list .ip-addr")
                check(act_ip.count() >= 1 and act_ip.nth(0).inner_text() == SHORT and act_ip.nth(0).get_attribute("title") == IPV6,
                      "%s: activity list shortens the IPv6 with tooltip" % tag)

                if SHOTS:
                    pg.locator(".np-panel").screenshot(path=str(SHOTS / ("now-playing-%s.png" % tag)))
                    pg.screenshot(path=str(SHOTS / ("activity-page-%s.png" % tag)), full_page=True)

                if count == 1:
                    pg.goto(BASE + "/#/settings/account", wait_until="domcontentloaded")
                    pg.wait_for_selector(".dev-list .dev-row", timeout=20000)
                    pg.wait_for_timeout(400)
                    over_dev = pg.evaluate(OVERFLOW_JS, ".dev-list .dev-row")
                    check(not over_dev, "%s: signed-in devices keep the address inside %s" % (label, over_dev[:3] if over_dev else ""))
                    d_ip = pg.locator(".dev-list .ip-addr")
                    check(d_ip.count() >= 1 and d_ip.nth(0).inner_text() == SHORT and d_ip.nth(0).get_attribute("title") == IPV6,
                          "%s: signed-in devices shorten the IPv6 with tooltip" % label)
                    if SHOTS:
                        pg.locator(".dev-list").screenshot(path=str(SHOTS / ("signed-in-devices-%s.png" % label)))

                # 2.12.8: Settings tabs have an icon, no border / fill; selected icon + text purple
                if count == 1 and label in ("desktop", "phone"):
                    pg.goto(BASE + "/#/settings/activity", wait_until="domcontentloaded")
                    pg.wait_for_selector(".set-tabs button", timeout=20000)
                    pg.mouse.move(2, 2)
                    pg.wait_for_timeout(400)
                    info = pg.evaluate(TABS_JS)
                    n = len(info["tabs"])
                    check(n == 12, "%s: admin sees 12 Settings tabs (%d)" % (label, n))
                    check(all(t["icon"] for t in info["tabs"]), "%s: every Settings tab has an icon to the left of its label %s" % (label, [t["label"] for t in info["tabs"] if not t["icon"]]))
                    check(all(t["iconLeft"] for t in info["tabs"]), "%s: each icon is to the left of the label" % label)
                    nob = [t for t in info["tabs"] if t["border"] or t["bg"]]
                    check(not nob, "%s: no tab has a border or filled background %s" % (label, [(t["label"], t["borderW"], t["bgc"]) for t in nob]))
                    on = [t for t in info["tabs"] if t["on"]]
                    off = [t for t in info["tabs"] if not t["on"]]
                    check(len(on) == 1 and on[0]["selected"] == "true" and all(t["selected"] == "false" for t in off),
                          "%s: one selected tab, aria-selected matches" % label)
                    purple = info["purple"]
                    check(on and on[0]["color"] == purple and on[0]["iconColor"] == purple,
                          "%s: selected tab text and icon are the theme purple (%s / %s, want %s)" % (label, on and on[0]["color"], on and on[0]["iconColor"], purple))
                    check(all(t["color"] == info["muted"] for t in off), "%s: unselected tabs are muted gray" % label)
                    check(on and on[0]["underline"], "%s: selected tab has the purple underline" % label)
                    if label == "phone":
                        check(info["scrollable"], "%s: tab row scrolls sideways (scrollWidth %s > clientWidth %s)" % (label, info["scrollW"], info["clientW"]))
                        check(info["docW"] <= info["winW"] + 1, "%s: no horizontal page scroll from the tabs" % label)
                    # keyboard focus visible
                    pg.locator(".set-tabs button").nth(0).focus()
                    pg.keyboard.press("Shift+Tab"); pg.keyboard.press("Tab")
                    foc = pg.evaluate("""() => { const b = document.activeElement; const cs = getComputedStyle(b);
                        return {inTabs: !!b.closest('.set-tabs'), fv: b.matches(':focus-visible'), ow: cs.outlineWidth, os: cs.outlineStyle, oc: cs.outlineColor}; }""")
                    check(foc["inTabs"] and foc["fv"] and foc["os"] != "none" and float(str(foc["ow"]).replace("px", "") or 0) >= 2,
                          "%s: keyboard focus on a Settings tab shows an outline %s" % (label, foc))
                    if SHOTS:
                        pg.mouse.move(2, 2)
                        pg.evaluate("() => document.activeElement && document.activeElement.blur()")
                        pg.wait_for_timeout(200)
                        pg.locator(".set-tabs").screenshot(path=str(SHOTS / ("settings-tabs-%s.png" % label)))
                        pg.screenshot(path=str(SHOTS / ("settings-tabs-page-%s.png" % label)))
                    # Android TV WebView: TV focus ring on the tabs is unchanged (white outline / ring)
                    if label == "desktop":
                        pg.evaluate("() => document.documentElement.classList.add('tv-mode')")
                        pg.locator(".set-tabs button").nth(3).focus()
                        pg.keyboard.press("Shift+Tab"); pg.keyboard.press("Tab")
                        tvf = pg.evaluate("""() => { const b = document.activeElement; const cs = getComputedStyle(b);
                            return {inTabs: !!b.closest('.set-tabs'), ow: cs.outlineWidth, os: cs.outlineStyle, oc: cs.outlineColor, shadow: cs.boxShadow}; }""")
                        check(tvf["inTabs"] and tvf["os"] != "none" and float(str(tvf["ow"]).replace("px", "") or 0) >= 3,
                              "tv-mode: focused Settings tab keeps the TV focus outline %s" % tvf)
                        if SHOTS:
                            pg.locator(".set-tabs").screenshot(path=str(SHOTS / "settings-tabs-tv-focus.png"))
                        pg.evaluate("() => document.documentElement.classList.remove('tv-mode')")
                ctx.close()
        br.close()


db.migrate()
auth.create_user("test-admin", "Fake-Pass-2128", is_admin=True, must_change=False)
log = open(Path(TMP) / "server.log", "w")
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
                       cwd=str(ROOT), env=dict(os.environ), stdout=log, stderr=subprocess.STDOUT)
try:
    for _ in range(100):
        try:
            urllib.request.urlopen(BASE + "/api/health", timeout=2); break
        except Exception:
            time.sleep(0.2)
    run()
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:
        srv.kill()
    log.close()

print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
