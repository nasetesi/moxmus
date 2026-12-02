"""2.9.3: a title that is on two shares is shown and played from the faster share, and the details page lists
every copy as another way to watch."""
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
TMP = tempfile.mkdtemp(prefix="ms-v293-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_TMDB_KEY", None)
from app import auth, db, server, settings, sharehealth, titles, version  # noqa: E402

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.3 share speed")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 3), "version is 2.9.3 or later (%s)" % version.__version__)
db.migrate()
auth.create_user("admin", "TestPass14!", is_admin=True)
U = {"id": 1, "is_admin": 1}
now = int(time.time())
PRIMARY, SECONDARY = 2, 1          # share ids; the admin's order puts Primary first, as on the real server
with db.tx() as c:
    c.execute("INSERT INTO shares(id,name,kind,remote,mount_point,created_at,allow_write) VALUES(1,'Secondary Server','smb','//secondary/main','',?,0)", (now,))
    c.execute("INSERT INTO shares(id,name,kind,remote,mount_point,created_at,allow_write) VALUES(2,'Primary Server','smb','//primary/main','',?,0)", (now,))
    for lid, name, kind, sid, so in [(2, "Primary Movies", "movies", 2, 1), (1, "Secondary Movies", "movies", 1, 2), (7, "Local Movies", "movies", None, 3)]:
        c.execute("INSERT INTO libraries(id,name,kind,path,share_id,scan_interval_h,created_at,sort_order) VALUES(?,?,?,?,?,0,?,?)",
                  (lid, name, kind, TMP + "/lib%d" % lid, sid, now, so))
NEXT = {"id": 100}

def add(lib, title, w=1920, h=1080, bitrate=8_000_000, size=2 * 1024 ** 3, path=None):
    NEXT["id"] += 1
    i = NEXT["id"]
    with db.tx() as c:
        c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,vcodec,acodec,duration) "
                  "VALUES(?,?,?,?,?,?,?,2020,?,?,?,?,1,?,?,?,7200)",
                  (i, lib, path or "%s/lib%d/%s.%d.mkv" % (TMP, lib, title, i), "video", "movie", title, title.lower(), w, h, bitrate, size, now - i, "hevc", "eac3"))
    return i

def online(*libs):
    for lid in (1, 2):
        sharehealth._state[lid] = {"state": "online" if lid in libs else "offline", "reason": "", "ms": 5, "checked_at": time.time()}

def speeds(**kw):
    sharehealth._speed = {}
    for k, v in kw.items():
        sharehealth._speed[{"secondary": SECONDARY, "primary": PRIMARY}[k]] = {"mbps": float(v), "at": time.time()}

online(1, 2)
speeds()
check(sharehealth.tier(None) == 0, "a local folder is tier 0")
check(sharehealth.tier(SECONDARY) == 1, "a share that was never measured is tier 1")
speeds(secondary=488, primary=38.5)
check(sharehealth.tier(SECONDARY) == 0 and sharehealth.tier(PRIMARY) == 1, "488 MB/s is fast, 38.5 MB/s is medium")
speeds(primary=13)
check(sharehealth.tier(PRIMARY) == 2 and sharehealth.tier(PRIMARY, "slow") == 3, "13 MB/s is slow; answering slowly right now is one tier worse")
speeds()
v1 = sharehealth.note_speed(SECONDARY, 400)
v2 = sharehealth.note_speed(SECONDARY, 200)
check(v1 == 400 and v2 == 300, "readings are smoothed (400 then 200 -> %s)" % v2)
sharehealth._speed = None
check(sharehealth.speed(SECONDARY)["mbps"] == 300, "the figure is kept across a restart (settings table)")
check(json.loads(settings.get(sharehealth.SPEED_KEY))[str(SECONDARY)]["mbps"] == 300, "... as JSON under share_speed")
check(sharehealth.get({"id": 1, "share_id": SECONDARY})["mbps"] == 300 and sharehealth.get({"id": 7, "share_id": None}) is None,
      "the library health answer carries the speed; a local folder has no health entry")

big = Path(TMP) / "big.bin"
big.write_bytes(os.urandom(1024 * 1024) * 3)
box = {}
sharehealth._read_speed(str(big), box)
check(box.get("mbps", 0) > 1, "reading a real file gives a speed (%.0f MB/s)" % box.get("mbps", 0))
box = {}
sharehealth._read_speed(str(big) + ".missing", box)
check("mbps" not in box and box.get("err"), "a file that is gone gives no speed, no exception")

# the probe: one large file per share, only when due and nobody is streaming
os.makedirs(TMP + "/lib1", exist_ok=True); os.makedirs(TMP + "/lib2", exist_ok=True)
shutil.copy(big, TMP + "/lib1/probe.mkv"); shutil.copy(big, TMP + "/lib2/probe.mkv")
add(1, "Probe", path=TMP + "/lib1/probe.mkv")
add(2, "Probe", path=TMP + "/lib2/probe.mkv")
speeds()
check(sharehealth.probe_speeds(busy=True) == {}, "nothing is measured while someone is streaming")
got = sharehealth.probe_speeds(busy=False)
check(set(got) == {SECONDARY, PRIMARY} and all(v > 1 for v in got.values()), "both shares are measured when the server is quiet (%s)" % {k: int(v) for k, v in got.items()})
check(sharehealth.probe_speeds(busy=False) == {}, "and not again until SPEED_EVERY_S has passed")
check(set(sharehealth.probe_speeds(busy=False, now=time.time() + sharehealth.SPEED_EVERY_S + 1)) == {SECONDARY, PRIMARY}, "then they are measured again")
online(1)
speeds()
check(set(sharehealth.probe_speeds(busy=False)) == {SECONDARY}, "a share that is offline is not read")
online(1, 2)

print("2.9.3 the faster share wins")
ids = {}
for lib in (2, 1):
    ids[(lib, "alpha")] = add(lib, "Alpha")
    ids[(lib, "bravo4k")] = add(lib, "Bravo", 3840, 2160, 30_000_000, 40 * 1024 ** 3)
ids[(1, "bravo1080")] = add(1, "Bravo", 1920, 1080, 9_000_000)
ids[(2, "only")] = add(2, "Only On Primary")
ids[(7, "local")] = add(7, "Alpha")

def shown(q):
    return {i["title"]: i["library_id"] for i in server.search(q, u=U)["items"]}

speeds()
with db.tx() as c:
    c.execute("DELETE FROM items WHERE library_id=7")
check(titles.lib_rank()[2] < titles.lib_rank()[1], "no measurements: the admin's order decides, as before (Primary first)")
check(shown("alpha") == {"Alpha": 2}, "... so Alpha is shown from Primary")
speeds(secondary=488, primary=38.5)
check(titles.lib_rank()[1] < titles.lib_rank()[2], "Secondary measured faster: it now ranks first")
check(shown("alpha") == {"Alpha": 1}, "Alpha is shown from Secondary")
check(shown("bravo") == {"Bravo": 1} and server.search("bravo", u=U)["items"][0]["id"] == ids[(1, "bravo4k")], "Bravo too, and still its 4K file")
check(shown("only on") == {"Only On Primary": 2}, "a title that is only on the slower share is still shown")
speeds(secondary=450, primary=300)
check(titles.lib_rank()[2] < titles.lib_rank()[1], "both fast: the admin's order decides between them (no flip on small differences)")
speeds(secondary=488, primary=38.5)
online(2)
check(shown("alpha") == {"Alpha": 2}, "the faster share offline: the other copy is shown")
online(1, 2)
sharehealth._state[1]["state"] = "slow"
speeds(secondary=120, primary=110)
check(titles.lib_rank()[2] < titles.lib_rank()[1], "a share answering slowly right now loses to an equally fast one")
sharehealth._state[1]["state"] = "online"
speeds(secondary=488, primary=38.5)
settings.put("prefer_fast_share", "0")
check(titles.lib_rank()[2] < titles.lib_rank()[1] and shown("alpha") == {"Alpha": 2}, "prefer_fast_share = 0: back to the admin's order alone")
settings.put("prefer_fast_share", "1")
add(7, "Alpha")
check(shown("alpha") == {"Alpha": 7} or shown("alpha") == {"Alpha": 1}, "a local folder counts as fast (tier 0; the admin's order decides against a fast share)")
with db.tx() as c:
    c.execute("DELETE FROM items WHERE library_id=7")

print("2.9.3 other ways to watch")
it = db.row("SELECT * FROM items WHERE id=?", (ids[(1, "bravo4k")],))
v = server._versions(it)
ways = v["ways"]
check([w["id"] for w in ways] == [ids[(1, "bravo4k")], ids[(1, "bravo1080")], ids[(2, "bravo4k")]],
      "three ways to watch Bravo: the fast share's 4K, its 1080p, then the other share's 4K")
check(ways[0]["current"] and ways[0]["preferred"] and ways[0]["source"] == "Secondary Server" and ways[0]["speed"] == "fast" and ways[0]["mbps"] == 488,
      "the first is this file, marked preferred, with its share and speed")
check(ways[2]["source"] == "Primary Server" and ways[2]["speed"] == "medium" and ways[2]["library"] == "Primary Movies" and not ways[2]["current"],
      "the other share's copy names its share and library")
check(all(w["online"] for w in ways) and ways[1]["res"] == "1080p", "each says whether it is reachable, and its resolution")
check([x["id"] for x in v["versions"]] == [ids[(1, "bravo4k")], ids[(1, "bravo1080")]] and v["copies"] == 1, "`versions` and `copies` are unchanged for older apps")
it2 = db.row("SELECT * FROM items WHERE id=?", (ids[(2, "bravo4k")],))
w2 = server._versions(it2)["ways"]
check([w["id"] for w in w2][0] == ids[(1, "bravo4k")] and [w["current"] for w in w2] == [False, False, True] and w2[0]["preferred"],
      "opened on the slower copy: the list is the same, the faster copy is still first and preferred")
check(server._versions(db.row("SELECT * FROM items WHERE id=?", (ids[(2, "only")],)))["ways"] == [], "a title with one file has no list")
online(2)
w3 = server._versions(it)["ways"]
check(w3[0]["id"] == ids[(2, "bravo4k")] and [w["online"] for w in w3] == [True, False, False], "a share that is offline: its copies go last and are marked")
online(1, 2)

print("2.9.3 the page")
js = (ROOT / "app/static/app.js").read_text()
a = js.index("  const ways = it.ways || [];")
b = js.index('  const offHtml = it.unavailable')
node = shutil.which("node")
if not node:
    check(False, "node is on PATH")
else:
    pre = """const esc = (s) => String(s == null ? "" : s);
const fmtMbps = (b) => b ? (b / 1e6).toFixed(b >= 1e7 ? 0 : 1) + " Mbps" : "";
const fmtSize = (b) => (b / 1024 ** 3).toFixed(1) + " GB";
const isTvMode = () => false;   // 2.9.6: the block asks; the TV row has its own tests in test_v296.py
function render(it) { const vers = it.versions || [];
""" + js[a:b] + "\n return verHtml; }\n"
    ways_json = json.dumps(ways)
    src = pre + "const W = " + ways_json + ";\nconst out = { fast: render({ id: W[0].id, ways: W, versions: [] }),\n" \
        " slow: render({ id: W[2].id, ways: W.map((w, n) => Object.assign({}, w, { current: n === 2 })), versions: [] }),\n" \
        " none: render({ id: 1, ways: [], versions: [] }),\n" \
        " old: render({ id: 5, versions: [{ id: 5, res: '4K', vcodec: 'hevc' }, { id: 6, res: '1080p', vcodec: 'h264' }] }) };\nconsole.log(JSON.stringify(out));\n"
    r = subprocess.run([node, "-e", src], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the ways block runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-400:]))
    if r.returncode == 0:
        o = json.loads(r.stdout)
        check("Other ways to watch" in o["fast"] and o["fast"].count('role="menuitemradio"') == 3, "three copies: an 'Other ways to watch' list with three entries (a themed menu since 2.9.9)")
        check("Secondary Server (Secondary Movies) — fastest" in o["fast"] or "Secondary Server — fastest" in o["fast"], "the preferred copy on the fast share says fastest")
        check("Primary Server" in o["fast"] and "Playing from <b>Secondary Server</b>, the faster connection." in o["fast"], "it says where it is playing from")
        check('Switch to Secondary Server</a>, the faster connection.' in o["slow"] and "Playing from <b>Primary Server</b>." in o["slow"],
              "opened on the slower copy: a link to switch to the faster one")
        check(o["none"] == "", "one copy: nothing extra on the page")
        check('<label for="ver-sel">Version</label>' in o["old"], "an answer without `ways` (an older server) still gets the Version list")
check('if ($("#ver-sel")) $("#ver-sel").onchange = (e) => { location.hash = "#/item/" + e.target.value; };' in js, "choosing an entry opens that copy")

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
