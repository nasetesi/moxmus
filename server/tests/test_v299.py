"""2.9.9: on the TV layout the film page has no Download button and no "..." menu (MS-102); browser and phone keep both."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import version

failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.9 TV film page without Download and '...'")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 9), "version is 2.9.9 or later (%s)" % version.__version__)

js = (ROOT / "app/static/app.js").read_text()

# ---- the "..." menu: run the page's own expression with and without TV mode
a = js.index("  const moreMenu = (")
b = js.index("\n", js.index('<div class="more-menu" id="more-menu"', a)) + 1
more_src = js[a:b]
node = shutil.which("node")
if not node:
    check(False, "node is on PATH")
else:
    prog = "\n".join([
        "let TVMODE = false; const isTvMode = () => TVMODE;",
        "function menu(ME, adminItems, userItems) {",
        more_src,
        "  return moreMenu; }",
        "const A = ['<a>Fix match</a>'], U = ['<a>File info</a>'];",
        "const out = {};",
        "out.deskAdmin = menu({ is_admin: true }, A, U);",
        "out.deskUser = menu({ is_admin: false }, [], U);",
        "out.deskEmpty = menu({ is_admin: true }, [], []);",
        "TVMODE = true;",
        "out.tvAdmin = menu({ is_admin: true }, A, U);",
        "out.tvUser = menu({ is_admin: false }, [], U);",
        "console.log(JSON.stringify(out));",
        "",
    ])
    r = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the menu expression runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    if r.returncode == 0:
        o = json.loads(r.stdout)
        check('id="more"' in o["deskAdmin"] and "Fix match" in o["deskAdmin"] and "File info" in o["deskAdmin"],
              "browser / phone, admin: the '...' button and its menu are there as before")
        check(o["deskUser"] == "" and o["deskEmpty"] == "", "browser / phone: still no menu for non-admins or when it would be empty")
        check(o["tvAdmin"] == "", "TV, admin: no '...' button and no menu")
        check(o["tvUser"] == "", "TV, non-admin: none either")

# ---- the Download button: same check on the page's own template expression
i = js.index('<button class="btn ghost dl-btn" id="dl-btn"')
line_start = js.rfind("\n", 0, i) + 1
line_end = js.index("\n", i)
dl_line = js[line_start:line_end].strip()
check(dl_line.startswith('${OFF.on() && !isTvMode() && it.media_type === "video" ?'),
      "the Download button is only written outside TV mode (and only for video, when downloads are on)")
if node:
    expr = dl_line[2:dl_line.rindex("}")]          # the expression inside ${ ... }
    prog = "\n".join([
        "let TVMODE = false; const isTvMode = () => TVMODE;",
        "let ON = true; const OFF = { on: () => ON };",
        "const dlBtnLabel = () => 'Download';",
        "const f = (it) => (" + expr + ");",
        "const out = {};",
        "out.desk = f({ id: 1, media_type: 'video' });",
        "out.deskAudio = f({ id: 1, media_type: 'audio' });",
        "ON = false; out.deskOff = f({ id: 1, media_type: 'video' }); ON = true;",
        "TVMODE = true; out.tv = f({ id: 1, media_type: 'video' });",
        "console.log(JSON.stringify(out));",
        "",
    ])
    r = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the Download expression runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    if r.returncode == 0:
        o = json.loads(r.stdout)
        check('id="dl-btn"' in o["desk"], "browser / phone: the Download button is there as before")
        check(o["deskAudio"] == "" and o["deskOff"] == "", "browser / phone: still none for music, or when downloads are off")
        check(o["tv"] == "", "TV: no Download button")

# ---- nothing else on the TV film page went away, and nothing breaks without the two buttons
k = js.index('<div class="actions main-actions">')
acts = js[k:js.index("${moreMenu}", k) + 12]
check('id="resume"' in acts and 'id="play"' in acts and 'id="watched"' in acts, "Resume, Play from start and Mark watched are still written for every layout")
check('if ($("#dl-btn")) $("#dl-btn").onclick' in js, "the Download handler is only bound when the button exists")
check('const btn = $("#" + btnId), menu = $("#" + menuId); if (!btn || !menu) return;' in js,
      "the '...' handlers are only bound when the button exists (as for non-admins, who never had it)")
check('class="actions ways-row"' in js, "'Another way to watch' (2.9.6) is untouched")


print("2.9.9 'Another way to watch' as the site's themed menu (browser and phone)")
css = (ROOT / "app/static/style.css").read_text()
wa = js.index("  const ways = it.ways || [];")
wb = js.index("  const offHtml = it.unavailable")
W = [
    {"id": 7320, "current": True, "preferred": True, "res": "4K", "vcodec": "hevc", "bitrate": 6400000, "size": 4617089843,
     "library": "Secondary Movies", "source": "Secondary Server", "online": True, "speed": "fast"},
    {"id": 7299, "current": False, "preferred": False, "res": "4K", "vcodec": "hevc", "bitrate": 6400000, "size": 4617089843,
     "library": "Primary Movies", "source": "Primary Server", "online": True, "speed": "medium"},
    {"id": 7301, "current": False, "preferred": False, "res": "1080p", "vcodec": "h264", "bitrate": 2000000, "size": 1717986918,
     "library": "Primary Movies", "source": "Primary Server", "online": False, "speed": "medium"},
]
if node:
    prog = "\n".join([
        'const esc = (s) => String(s == null ? "" : s);',
        'const fmtMbps = (b) => b ? (b / 1e6).toFixed(b >= 1e7 ? 0 : 1) + " Mbps" : "";',
        'const fmtSize = (b) => (b / Math.pow(1024, 3)).toFixed(1) + " GB";',
        "let TVMODE = false; const isTvMode = () => TVMODE;",
        "function render(it) { const vers = it.versions || [];",
        js[wa:wb],
        " return verHtml; }",
        "const W = " + json.dumps(W) + ";",
        "const out = { desk: render({ id: 7320, ways: W, versions: [] }),",
        "  two: render({ id: 7320, ways: W.slice(0, 2), versions: [] }),",
        "  old: render({ id: 5, versions: [{ id: 5, res: '4K', vcodec: 'hevc' }, { id: 6, res: '1080p', vcodec: 'h264' }] }) };",
        "TVMODE = true; out.tv = render({ id: 7320, ways: W, versions: [] });",
        "console.log(JSON.stringify(out));",
        "",
    ])
    r = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the ways block runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    if r.returncode == 0:
        o = json.loads(r.stdout)
        d = o["desk"]
        check("<select" not in d and "<option" not in d, "browser / phone: no browser drop-down any more")
        check('class="btn ghost ways-btn" id="ways-btn"' in d and 'aria-haspopup="menu"' in d and 'aria-expanded="false"' in d,
              "a button opens the list")
        check('<span class="ways-cur">4K \u00b7 HEVC \u00b7 6.4 Mbps \u00b7 4.3 GB \u2014 Secondary Server \u2014 fastest</span>' in d,
              "the button names the copy that is open")
        check('class="more-menu ways-menu" id="ways-menu" role="menu" hidden' in d,
              "the list is the shared frosted panel (.more-menu), closed to begin with")
        check(d.count('role="menuitemradio"') == 3 and d.count('aria-checked="true"') == 1 and d.count("ways-check") == 1,
              "one row per copy, the open one ticked")
        check('data-way="7299"' in d and 'data-way="7301" disabled' in d and d.count(" disabled") == 1,
              "each row carries its copy; one on an offline share cannot be chosen")
        check("Other ways to watch" in d and "Playing from <b>Secondary Server</b>" in d, "the label and the 'Playing from' note are still there")
        check("Another way to watch" in o["two"] and o["two"].count('role="menuitemradio"') == 2, "two copies: 'Another way to watch'")
        check('<label for="ver-sel">Version</label><select id="ver-sel">' in o["old"],
              "an answer without `ways` (an older server) still gets the plain Version list")
        check("ways-btn" not in o["tv"] and 'class="actions ways-row"' in o["tv"], "the TV layout keeps its row of buttons")
check('function bindWaysMenu() { bindPopMenu("ways-btn", "ways-menu", "ways"); }' in js
      and 'function bindMoreMenu() { bindPopMenu("more", "more-menu", "more"); }' in js,
      "the list opens and closes with the same code as the '...' menu")
bp = js[js.index("function bindPopMenu(btnId, menuId, name) {"):js.index("async function viewItem(id) {")]
check('e.key === "ArrowDown"' in bp and 'e.key === "ArrowUp"' in bp and 'e.key === "Escape"' in bp,
      "arrow keys move through it and Esc closes it")
check("!wrap.contains(e.target)" in bp, "a click outside its own wrapper closes it (the two menus do not hold each other open)")
check(':not([disabled])' in bp, "a row that cannot be chosen is skipped by the keyboard")
cs = js[js.index("function closeSiblingPops(except) {"):js.index("function setSysOpen(")]
check('except !== "ways"' in cs and '"ways-menu"' in cs, "opening another menu closes it")
check("bindWaysMenu();" in js[js.index("async function viewItem(id) {"):], "it is wired on every film page")
check('$$("#view [data-way]").forEach' in js, "choosing a row opens that copy (the handler the TV buttons use)")
i9 = css.index('/* 2.9.9: the "Another way to watch" menu')
blk9 = css[i9:]
check(".ways-menu .ways-check{" in blk9 and "var(--acc-text)" in blk9, "the tick is in the theme's purple")
check("html:not(.tv-mode) .detail .vers .ways-btn{" in blk9 and "backdrop-filter:blur(" in blk9 and "rgba(18,20,26,.30)" in blk9,
      "the button is see-through like the other film page buttons")
check(".ss-panel,.acct-menu,.more-menu,.ml-menu,.pl-pop,.ab-vol-pop,.gs-menu{" in css and "background:var(--pop-bg)" in css,
      "the panel look comes from the shared dropdown theme")
check("@media (max-width:820px)" in css and ".more-menu{position:fixed" in css, "on a phone the shared panel opens as a sheet at the bottom")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
