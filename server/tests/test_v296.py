"""2.9.6: on the TV layout the other copies of a title are buttons the remote can reach (MS-100), and the
same-network check matches the whole IPv6 prefix of the site, not one VLAN (MS-99)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v296-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_TRUSTED_PROXIES", None)
from app import db, discover, netutil, samenet, settings, version  # noqa: E402

failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.6 same network: other VLANs of the same site (MS-99)")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 6), "version is 2.9.6 or later (%s)" % version.__version__)
db.migrate()
settings.put("trusted_proxies", "192.0.2.20")
netutil.invalidate()
discover._addresses = lambda: ["192.0.2.10"]
discover.listen_port = lambda: 8099
SERVER6 = "2606:4700:aa:bb11:1:2:3:4"          # the server's VLAN
samenet._state.update({"nonce": "", "ips": [{"ip": SERVER6, "at": time.time()}], "last_try": 0.0})
check(samenet.v6_prefix() == 56, "the IPv6 prefix compared is a /56 by default")
check(samenet.same_network("2606:4700:aa:bb11::99") is True, "the same VLAN (/64) still matches")
check(samenet.same_network("2606:4700:aa:bb12:9:9:9:9") is True,
      "another VLAN of the same site (same /56, other /64) matches now -- the other-VLAN TV case")
check(samenet.same_network("2606:4700:aa:bbff::1") is True, "the far end of the /56 matches")
check(samenet.same_network("2606:4700:aa:bc11::1") is False, "the next /56 does not")
check(samenet.same_network("2606:4700:ab:bb11::1") is False and samenet.same_network("2607:4700:aa:bb11::1") is False,
      "another site or provider does not")
check(samenet.hint("192.0.2.20", {"cf-connecting-ip": "2606:4700:aa:bb12::77"}) == {"same": True, "url": "http://192.0.2.10:8099"},
      "a TV on the other VLAN, through the proxy, is offered the LAN address")
settings.put("same_network_v6_prefix", "64")
check(samenet.v6_prefix() == 64 and samenet.same_network("2606:4700:aa:bb12::1") is False
      and samenet.same_network("2606:4700:aa:bb11::5") is True, "same_network_v6_prefix = 64 goes back to one VLAN")
settings.put("same_network_v6_prefix", "48")
check(samenet.same_network("2606:4700:aa:ff00::1") is True and samenet.same_network("2606:4700:ab::1") is False,
      "48 widens it to the /48")
for bad, want in (("8", 48), ("120", 64), ("junk", 56), ("", 56)):
    settings.put("same_network_v6_prefix", bad)
    check(samenet.v6_prefix() == want, "a setting of %r is read as /%d" % (bad, want))
settings.put("same_network_v6_prefix", "56")
samenet._state["ips"] = [{"ip": "93.184.216.34", "at": time.time()}]
check(samenet.same_network("93.184.216.34") is True and samenet.same_network("93.184.216.35") is False,
      "IPv4 is unchanged: the same address only")

print("2.9.6 other ways to watch on the TV layout (MS-100)")
js = (ROOT / "app/static/app.js").read_text()
a = js.index("  const ways = it.ways || [];")
b = js.index("  const offHtml = it.unavailable")
W = [
    {"id": 7320, "current": True, "preferred": True, "res": "4K", "vcodec": "hevc", "bitrate": 6400000, "size": 4617089843,
     "library": "Secondary Movies", "source": "Secondary Server", "online": True, "speed": "fast"},
    {"id": 7299, "current": False, "preferred": False, "res": "4K", "vcodec": "hevc", "bitrate": 6400000, "size": 4617089843,
     "library": "Primary Movies", "source": "Primary Server", "online": True, "speed": "medium"},
    {"id": 7301, "current": False, "preferred": False, "res": "1080p", "vcodec": "h264", "bitrate": 2000000, "size": 1717986918,
     "library": "Primary Movies", "source": "Primary Server", "online": False, "speed": "medium"},
]
node = shutil.which("node")
if not node:
    check(False, "node is on PATH")
else:
    pre = "\n".join([
        'const esc = (s) => String(s == null ? "" : s);',
        'const fmtMbps = (b) => b ? (b / 1e6).toFixed(b >= 1e7 ? 0 : 1) + " Mbps" : "";',
        'const fmtSize = (b) => (b / Math.pow(1024, 3)).toFixed(1) + " GB";',
        "let TVMODE = false; const isTvMode = () => TVMODE;",
        "function render(it) { const vers = it.versions || [];",
        js[a:b],
        " return verHtml; }",
        "",
    ])
    tail = "\n".join([
        "const W = " + json.dumps(W) + ";",
        "const out = {};",
        "TVMODE = true;",
        "out.tv3 = render({ id: 7320, ways: W, versions: [] });",
        "out.tv2 = render({ id: 7320, ways: W.slice(0, 2), versions: [] });",
        "out.tvOther = render({ id: 7299, ways: W.map((w, n) => Object.assign({}, w, { current: n === 1 })), versions: [] });",
        "out.tv1 = render({ id: 1, ways: [], versions: [] });",
        "TVMODE = false;",
        "out.desk = render({ id: 7320, ways: W, versions: [] });",
        "console.log(JSON.stringify(out));",
        "",
    ])
    r = subprocess.run([node, "-e", pre + tail], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the ways block runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-400:]))
    if r.returncode == 0:
        o = json.loads(r.stdout)
        tv = o["tv3"]
        check("<select" not in tv and 'id="ver-sel"' not in tv, "TV: no native select")
        check(tv.startswith('<div class="actions ways-row"'),
              "TV: the choices are a row in an `actions` block (a focus zone the remote already walks)")
        check(tv.count('class="btn ghost way-btn"') == 2 and 'data-way="7299"' in tv and 'data-way="7301"' in tv
              and 'data-way="7320"' not in tv, "TV: one button per other copy, none for the one that is open")
        check("4K · HEVC · 6.4 Mbps · 4.3 GB — Primary Server" in tv, "TV: a button says what and where")
        check(tv.count(" disabled") == 1 and 'data-way="7301" disabled' in tv,
              "TV: a copy on a share that is offline cannot be chosen (and is skipped by the remote)")
        check("Other ways to watch" in tv and "Now: Secondary Server (fastest)" in tv,
              "TV: the row has its label and says which copy is open")
        check("Another way to watch" in o["tv2"] and o["tv2"].count("way-btn") == 1,
              "TV: one other copy: 'Another way to watch', one button")
        check('data-way="7320"' in o["tvOther"] and "— fastest" in o["tvOther"] and "Now: Primary Server" in o["tvOther"],
              "TV, opened on the slower copy: the faster one is a button marked fastest")
        check(o["tv1"] == "", "TV: a title with one copy shows nothing extra")
        check('id="ways-menu"' in o["desk"] and "way-btn" not in o["desk"] and o["desk"].count('role="menuitemradio"') == 3,
              "desktop and phone keep the list")
check('$$("#view [data-way]").forEach(b => { b.onclick = () => { location.hash = "#/item/" + b.dataset.way; }; });' in js,
      "pressing a button opens that copy")
z = js[js.index("  detailZones(items) {"):js.index("  moveInDetail(dir, cur, items) {")]
check('el.closest(".actions, .main-actions, .pli-actions")' in z,
      "the film page's first focus zone is every button in an `actions` block (so Up from Resume finds the row above it)")
ci = js.index("  candidates() {")
check('"#view .btn:not([disabled])"' in js[ci:ci + 2600], "enabled buttons in the page are remote targets")
vi = js.index("${verHtml}${offHtml}")
check('<div class="actions main-actions">' in js[vi:vi + 120], "the row sits directly above Resume / Play")
check(".ways-row{" in (ROOT / "app/static/style.css").read_text(), "the row has its style")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
