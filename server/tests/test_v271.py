"""2.7.1: sharing fixes found by testing 2.7.0 on two real servers. Schema stays 16.

    PYTHONPATH=<site with fastapi/uvicorn> python3 tests/test_v271.py

Two servers talk to each other over 127.0.0.1: A runs in this process (and shares to B), B runs in a subprocess (and shares
back to A), so every case covers BOTH directions on one peer row -- the situation 2.7.0 got wrong. Made-up logins only.
Covers: a shared title's playback object and credits (cast, directors, writers, similar), refusing pin/tag/match on shared
titles, only own libraries in an invite, Edit share (set_grants), stop / leave / remove per direction, a stop reaching the
recipient at once, the leave notice sent once and a 403 on it being quiet, the health dot, and the upgrade repair.
"""
import json
import logging
import os
import re
import sqlite3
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
TMP = tempfile.mkdtemp(prefix="ms-v271-")
DATA = TMP + "/data-a"
os.environ["MS_DATA_DIR"] = DATA
os.environ["MS_SESSION_DAYS"] = "30"

from app import auth, db, fed, keys, server, settings, useractivity  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def section(t):
    print(t, flush=True)


def wait(fn, secs=15, step=0.25):
    end = time.time() + secs
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


# ---- capture ERROR logs of the fed module on A: 2.7.0 logged a traceback for a refused leave notice
class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.records = []

    def emit(self, r):
        self.records.append(r)


CAP = _Cap()
logging.getLogger().addHandler(CAP)

PW = "TestPass14!"
now = int(time.time())
media = Path(DATA) / "media"
media.mkdir(parents=True, exist_ok=True)
clip = media / "a.mp4"
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "8", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-movflags", "+faststart", str(clip)], check=True)
for n in ("b", "c", "d", "e"):
    (media / (n + ".mp4")).write_bytes(clip.read_bytes())

db.migrate()
keys.ensure()
auth.create_user("admin", PW, is_admin=True)
auth.create_user("viewer", "TestView14!", is_admin=False)
settings.put("server_name", "North")


def add_lib(name, items):
    with db.tx() as c:
        c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", (name, "movies", str(media), 0, now))
        lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        for title, year, tmdb_id, fn in items:
            c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed, tmdb_id, "
                      "meta_status, vcodec, acodec, height, width) VALUES(?,?, 'video','movie',?,?,?,8,?,0,?,'matched','h264','aac',360,640)",
                      (lid, str(media / fn), title, title, year, now, tmdb_id))
    return lid


LIB_MOVIES = add_lib("Movies", [("Heat", 1995, 949, "a.mp4"), ("Casino", 1995, 524, "b.mp4")])
LIB_CLASSICS = add_lib("Classics", [("Ran", 1985, 11645, "c.mp4")])
with db.tx() as c:
    c.execute("INSERT INTO people(id, name) VALUES(1,'Al Pacino'),(2,'Robert De Niro'),(3,'Michael Mann'),(4,'Michael Mann Writer')")
    c.execute("INSERT INTO movie_cast(tmdb_id, person_id, character, ord) VALUES(949,1,'Vincent Hanna',0),(949,2,'Neil McCauley',1)")
    c.execute("INSERT INTO movie_crew(tmdb_id, person_id, job) VALUES(949,3,'director'),(949,4,'writer')")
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
BASE_A, BASE_B = "http://127.0.0.1:%d" % PORT_A, "http://127.0.0.1:%d" % PORT_B
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT_A, log_level="warning"), daemon=True).start()

DATA_B = TMP + "/data-b"
Path(DATA_B).mkdir()
child_b = r"""
import os, sys, time
os.environ["MS_DATA_DIR"] = %r
os.environ["MS_SESSION_DAYS"] = "30"
sys.path.insert(0, %r)
from app import auth, db, keys, server, settings
db.migrate(); keys.ensure()
auth.create_user("admin", "TestPass14!", is_admin=True)
auth.create_user("bob", "BobPass14!!", is_admin=False)
settings.put("server_name", "Harbor")
now = int(time.time())
for name, title, fn in (("Harbor Films", "Dune", "d.mp4"), ("Harbor Docs", "Planet", "e.mp4")):
    with db.tx() as c:
        c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", (name, "movies", %r, 0, now))
        lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed, vcodec, acodec, height, width) "
                  "VALUES(?,?, 'video','movie',?,?,2021,8,?,0,'h264','aac',360,640)", (lid, %r + "/" + fn, title, title, now))
import uvicorn
uvicorn.run(server.app, host="127.0.0.1", port=%d, log_level="warning")
""" % (DATA_B, str(ROOT), str(media), str(media), PORT_B)
proc_b = subprocess.Popen([sys.executable, "-c", child_b], cwd=str(ROOT), stdout=open(TMP + "/b.log", "w"), stderr=subprocess.STDOUT)


def req(base, path, method="GET", data=None, cookies=None, raw=False):
    h = {"Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(base + path, data=body, method=method, headers=h)
    cj = cookies if cookies is not None else CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    try:
        with opener.open(r, timeout=30) as resp:
            b = resp.read()
            if raw:
                return resp.status, b
            try:
                return resp.status, json.loads(b.decode())
            except Exception:
                return resp.status, b.decode(errors="replace")
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b.decode())
        except Exception:
            return e.code, b.decode(errors="replace")


def login(base, user, pw):
    cj = CookieJar()
    st, _ = req(base, "/api/login", "POST", {"username": user, "password": pw}, cookies=cj)
    return cj if st == 200 else None


def detail(b):
    d = b.get("detail") if isinstance(b, dict) else b
    return d if isinstance(d, str) else json.dumps(d)


def up(url):
    for _ in range(120):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=0.3).read()
            return True
        except Exception:
            time.sleep(0.1)
    return False


check(up(BASE_A) and up(BASE_B), "both servers started")
check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 1), "version is 2.7.1 or later (%s)" % __version__)
check(db.row("SELECT value FROM meta WHERE key='schema_version'")["value"] == str(db.SCHEMA_VERSION), "schema stays at the current version (2.7.1 adds none)")
ca = login(BASE_A, "admin", PW)
cb = login(BASE_B, "admin", PW)
check(ca is not None and cb is not None, "admins sign in on A and B")

# ================================================================ pair both ways
section("pairing A -> B and B -> A (one peer row each, direction both)")
st, c1 = req(BASE_A, "/api/sharing/codes", "POST", {"libraries": [LIB_MOVIES, LIB_CLASSICS], "perms": "stream", "max_quality": "1080p"}, cookies=ca)
check(st == 200 and c1.get("code"), "A makes a code for Movies + Classics (%s)" % detail(c1)[:120])
st, acc = req(BASE_B, "/api/sharing/accept", "POST", {"url": BASE_A, "code": c1["code"], "confirm": True, "my_url": BASE_B,
                                                       "expect_fp": keys.fingerprint()}, cookies=cb)
check(st == 200 and acc.get("ok"), "B adds A (%s)" % detail(acc)[:150])
st, shb = req(BASE_B, "/api/sharing", cookies=cb)
b_libs = {l["name"]: l["id"] for l in shb["libraries"]}
st, c2 = req(BASE_B, "/api/sharing/codes", "POST", {"libraries": [b_libs["Harbor Films"], b_libs["Harbor Docs"]], "perms": "stream"}, cookies=cb)
check(st == 200 and c2.get("code"), "B makes a code for its two libraries")
st, acc2 = req(BASE_A, "/api/sharing/accept", "POST", {"url": BASE_B, "code": c2["code"], "confirm": True, "my_url": BASE_A,
                                                        "expect_fp": c2.get("fingerprint") or ""}, cookies=ca)
if st != 200:   # the fingerprint pin is optional here; retry without it
    st, acc2 = req(BASE_A, "/api/sharing/accept", "POST", {"url": BASE_B, "code": c2["code"], "confirm": True, "my_url": BASE_A}, cookies=ca)
check(st == 200 and acc2.get("ok"), "A adds B (%s)" % detail(acc2)[:150])
pa = db.row("SELECT * FROM peers")
check(pa and pa["direction"] == "both" and pa["status"] == "active", "A's row for B is 'both' and active (%s %s)" % (pa and pa["direction"], pa and pa["status"]))
st, la = req(BASE_A, "/api/libraries", cookies=ca)
st, lb = req(BASE_B, "/api/libraries", cookies=cb)
rem_a = [l for l in la if l["id"] < 0]
rem_b = [l for l in lb if l["id"] < 0]
check(len(rem_a) == 2 and len(rem_b) == 2, "each side lists the other's two libraries (A %d, B %d)" % (len(rem_a), len(rem_b)))

# ================================================================ playback object and credits
section("a shared title opens in the web player (2.7.0: no `profiles`, so Play did nothing)")
st, items = req(BASE_B, "/api/libraries/%d/items" % next(l["id"] for l in rem_b if l["name"] == "Movies"), cookies=cb)
heat = next(i for i in items["items"] if i["title"] == "Heat")
casino = next(i for i in items["items"] if i["title"] == "Casino")
st, d = req(BASE_B, "/api/items/%d" % heat["id"], cookies=cb)
pb = d.get("playback") or {}
check(st == 200 and isinstance(pb.get("profiles"), list) and len(pb["profiles"]) >= 1 and pb["profiles"][0] in ("720p", "480p", "360p"), "playback.profiles is a list (%s)" % pb.get("profiles"))
need = ("hires", "audio_streams", "subtitles", "direct", "remux", "mime", "device_cap", "source_fits_cap", "hires_off", "src")
check(all(k in pb for k in need), "every key the player reads is there (missing: %s)" % [k for k in need if k not in pb])
check(not d.get("path") and not d.get("filename"), "no file path leaks")
check([c["name"] for c in d.get("cast", [])] == ["Al Pacino", "Robert De Niro"] and d["cast"][0]["character"] == "Vincent Hanna",
      "cast comes from the sharing server (%s)" % [c.get("name") for c in d.get("cast", [])])
check([x["name"] for x in d.get("directors", [])] == ["Michael Mann"] and [x["name"] for x in d.get("writers", [])] == ["Michael Mann Writer"],
      "directors and writers come through")
check(all(c.get("id") is None for c in d["cast"]), "no person pages for shared titles")
check([s["title"] for s in d.get("similar", [])] == ["Casino"] and d["similar"][0]["id"] == casino["id"] and d["similar"][0].get("reason") == "TMDB recommends",
      "similar movies map to this server's copy of the catalog (%s)" % [s.get("title") for s in d.get("similar", [])])
st, d2 = req(BASE_B, "/api/items/%d" % casino["id"], cookies=cb)
check(st == 200 and d2["cast"] == [] and [x["title"] for x in d2["similar"]] == ["Heat"], "a title without cast shows none, and its similar list works both ways (no error)")
st, hls = req(BASE_B, "/api/items/%d/hls/720p/index.m3u8" % heat["id"], cookies=cb, raw=True)
check(st == 200 and b"#EXTM3U" in hls, "the player's own HLS address works for a shared title (%s)" % st)

# follow the playlist chain the way hls.js does: master -> media playlist -> a segment
chain_ok, last = False, ""
try:
    text = hls.decode()
    for _ in range(3):
        lines = [l for l in text.splitlines() if l and not l.startswith("#")]
        if not lines:
            break
        nxt = lines[0]
        last = nxt
        if nxt.startswith("/"):
            nxt = BASE_B + nxt
        elif "://" not in nxt:
            nxt = BASE_B + "/api/items/%d/hls/" % heat["id"] + nxt
        st2, body2 = req(BASE_B, nxt[len(BASE_B):], cookies=cb, raw=True) if nxt.startswith(BASE_B) else req(nxt.split("/api/")[0], "/api/" + nxt.split("/api/", 1)[1], cookies=CookieJar(), raw=True)
        if st2 != 200:
            last = "%s -> %s %s" % (last[-60:], st2, str(body2)[:120])
            break
        if b".ts" in nxt.split("?")[0].encode() or not body2.startswith(b"#EXTM3U"):
            chain_ok = len(body2) > 0
            break
        text = body2.decode()
except Exception as e:
    last = "error %s" % e
check(chain_ok, "master playlist -> media playlist -> a segment all answer 200 (%s)" % last)
useractivity.flush()
check(db.row("SELECT COUNT(*) n FROM activity WHERE kind='share_play'")["n"] >= 1, "the sharing server recorded the watch")

section("admin-only match / pin / tag calls refuse shared titles")
check(req(BASE_B, "/api/items/%d/pin" % heat["id"], "POST", {"row": "recommended", "mode": 1}, cookies=cb)[0] == 400, "pin -> 400")
check(req(BASE_B, "/api/tags/apply", "POST", {"item_ids": [heat["id"]], "add": ["Kids"]}, cookies=cb)[0] == 400, "tag -> 400")
check(req(BASE_B, "/api/items/%d/match" % heat["id"], "POST", {"auto": True}, cookies=cb)[0] == 400, "match -> 400")
check(db.row("SELECT COUNT(*) n FROM item_tags WHERE item_id<0")["n"] == 0, "nothing was written for a negative id")

section("Invite someone: only this server's own libraries")
st, inv = req(BASE_B, "/api/invites", "POST", {"email": "new@example.com", "kind": "account", "all_libraries": False,
                                                 "libraries": [b_libs["Harbor Films"]] + [l["id"] for l in rem_b], "send": False}, cookies=cb)
check(st == 200, "invite is created (%s)" % detail(inv)[:100])
st, il = req(BASE_B, "/api/invites", cookies=cb)
row = next(i for i in il["invites"] if i["id"] == inv["id"])
check(all(x > 0 for x in (row.get("libraries") or [])) and b_libs["Harbor Films"] in (row.get("libraries") or []), "the invite keeps only own libraries (%s)" % row.get("libraries"))
st, bad = req(BASE_B, "/api/sharing/codes", "POST", {"libraries": [l["id"] for l in rem_b]}, cookies=cb)
check(st == 400, "a share code cannot carry a library shared with this server (%s)" % st)

# ================================================================ health dot
section("the dot: green when online, red only when unreachable")
fed.health_refresh(force=True)
ok = wait(lambda: all(l["health"]["state"] == "online" for l in fed.list_remote_libraries()) and fed._health.get(pa["id"], {}).get("ok"), 10)
check(ok, "A shows B's libraries online (green) after a check")
t0 = fed._health[pa["id"]]["at"]
fed.health_refresh()
check(fed._health[pa["id"]]["at"] == t0, "a second refresh within a minute does nothing (cheap)")
st, la = req(BASE_A, "/api/libraries", cookies=ca)
check(all(l["health"]["state"] == "online" for l in la if l["id"] < 0), "/api/libraries carries state online for remote libraries")

# ================================================================ Edit share (set_grants)
section("Edit share keeps what it should and ends streams on removed libraries")
peer_b_on_a = pa["id"]
with db.tx() as c:
    c.execute("UPDATE peer_grants SET max_streams_per_user=3 WHERE peer_id=?", (peer_b_on_a,))
# a live stream of B's admin on A's Classics library
st, ra = req(BASE_B, "/api/sharing/play", "POST", {"item_id": next(i for i in req(BASE_B, "/api/libraries/%d/items" % next(l["id"] for l in rem_b if l["name"] == "Classics"), cookies=cb)[1]["items"])["id"], "profile": "480p"}, cookies=cb)
check(st == 200 and ra.get("ticket"), "B starts a stream on Classics (%s)" % detail(ra)[:100])
st, pl = req(BASE_A, "/api/fed/play/%s/index.m3u8" % ra["ticket"], raw=True)
st, out = req(BASE_A, "/api/sharing/peers/%d/grants" % peer_b_on_a, "PUT",
              {"grants": [{"library_id": LIB_MOVIES, "max_quality": "720p"}]}, cookies=ca)
g = db.rows("SELECT * FROM peer_grants WHERE peer_id=?", (peer_b_on_a,))
check(st == 200 and len(g) == 1 and g[0]["library_id"] == LIB_MOVIES, "Classics was taken off, Movies stays (%s)" % detail(out)[:100])
check(g[0]["max_quality"] == "720p" and g[0]["max_streams_per_user"] == 3, "quality changed; streams-per-person kept at 3 (was reset to 1 in 2.7.0): %s %s" % (g[0]["max_quality"], g[0]["max_streams_per_user"]))
check(out.get("streams_ended", 0) >= 1, "the stream on the removed library was ended (%s)" % out.get("streams_ended"))
check(req(BASE_A, "/api/sharing/peers/%d/grants" % peer_b_on_a, "PUT", {"grants": [{"library_id": 99999}]}, cookies=ca)[0] == 400, "an unknown library is refused")
check(req(BASE_A, "/api/sharing/peers/%d/grants" % peer_b_on_a, "PUT", {"grants": [{"library_id": LIB_MOVIES, "max_quality": "bogus"}]}, cookies=ca)[0] == 400, "an unknown quality is refused")
check(req(BASE_A, "/api/sharing/peers/%d/grants" % peer_b_on_a, "PUT", {"grants": [{"library_id": -3}]}, cookies=ca)[0] == 400, "a negative (shared-with-me) library is refused")
gone = wait(lambda: [l["name"] for l in req(BASE_B, "/api/libraries", cookies=cb)[1] if l["id"] < 0 and l["peer_name"] == "North"] == ["Movies"], 15)
check(gone, "B no longer lists Classics (it stops by notice, within seconds)")
st, out = req(BASE_A, "/api/sharing/peers/%d/grants" % peer_b_on_a, "PUT", {"grants": [{"library_id": LIB_MOVIES}, {"library_id": LIB_CLASSICS, "max_streams": 4}]}, cookies=ca)
g = {r["library_id"]: r for r in db.rows("SELECT * FROM peer_grants WHERE peer_id=?", (peer_b_on_a,))}
check(st == 200 and set(g) == {LIB_MOVIES, LIB_CLASSICS} and g[LIB_MOVIES]["max_quality"] == "720p" and g[LIB_CLASSICS]["max_streams"] == 4,
      "adding a library back keeps the others' settings")
useractivity.flush()
check(db.row("SELECT COUNT(*) n FROM activity WHERE kind='share_edit'")["n"] >= 2, "Edit is in the Activity log")

# ================================================================ stop sharing: one direction only
section("A stops sharing with B: B's copy goes at once, and A still receives from B")
st, r = req(BASE_A, "/api/sharing/peers/%d/stop" % peer_b_on_a, "POST", {}, cookies=ca)
check(st == 200, "A stops sharing")
gone = wait(lambda: not [l for l in req(BASE_B, "/api/libraries", cookies=cb)[1] if l["id"] < 0], 15)
check(gone, "A's libraries disappear from B on their own (no Remove needed)")
pa = db.row("SELECT * FROM peers")
check(pa["status"] == "active" and pa["direction"] == "incoming", "A's row: still active, now incoming only (%s %s)" % (pa["status"], pa["direction"]))
st, la = req(BASE_A, "/api/libraries", cookies=ca)
check(len([l for l in la if l["id"] < 0]) == 2, "A still lists B's two libraries")
fed.check_health(pa["id"])
check(all(l["health"]["state"] == "online" for l in fed.list_remote_libraries()), "A's dot for B stays green (it was red in 2.7.0)")
items_b = req(BASE_A, "/api/libraries/%d/items" % next(l["id"] for l in la if l["id"] < 0 and l["name"] == "Harbor Films"), cookies=ca)[1]["items"]
st, pr = req(BASE_A, "/api/sharing/play", "POST", {"item_id": items_b[0]["id"], "profile": "480p"}, cookies=ca)
check(st == 200 and pr.get("ticket"), "A can still play B's title (%s)" % detail(pr)[:100])
st, shb = req(BASE_B, "/api/sharing", cookies=cb)
pb_row = shb["peers"][0]
check(pb_row["remote_state"] == "revoked_by_remote" and pb_row["status"] == "active" and pb_row["direction"] == "outgoing",
      "B's row: still shares to A (outgoing, active) and shows the notice (%s %s %s)" % (pb_row["remote_state"], pb_row["status"], pb_row["direction"]))
st, r = req(BASE_B, "/api/sharing/peers/%d/dismiss" % pb_row["id"], "POST", {}, cookies=cb)
st, shb = req(BASE_B, "/api/sharing", cookies=cb)
check(shb["peers"][0]["remote_state"] == "ok" and shb["peers"][0]["direction"] == "outgoing", "Dismiss clears the notice and keeps B sharing to A")

# ================================================================ remove: one leave notice, quiet 403
section("Remove one library: no notice; remove the last: one notice, and a refused one is quiet")
CAP.records.clear()
before = db.row("SELECT COUNT(*) n FROM activity WHERE kind='share_left'")["n"]
st, la = req(BASE_A, "/api/libraries", cookies=ca)
films = next(l for l in la if l["id"] < 0 and l["name"] == "Harbor Films")
docs = next(l for l in la if l["id"] < 0 and l["name"] == "Harbor Docs")
st, r = req(BASE_A, "/api/sharing/remote/%d" % films["id"], "DELETE", cookies=ca)
st, shb = req(BASE_B, "/api/sharing", cookies=cb)
check(st == 200 and len(shb["peers"][0]["grants"]) == 2, "removing the first library sends no leave notice (B still shares both)")
check(db.row("SELECT COUNT(*) n FROM peers WHERE status='active'")["n"] == 1, "the peer row stays active while one library remains")
# B had its row for A revoked behind our back: the leave is refused with 403 and must not log an error
st, r = req(BASE_B, "/api/sharing/peers/%d/stop" % shb["peers"][0]["id"], "POST", {}, cookies=cb)   # B stops sharing to A (A's copy leaves)
wait(lambda: not [l for l in req(BASE_A, "/api/libraries", cookies=ca)[1] if l["id"] < 0], 15)
check(not [l for l in req(BASE_A, "/api/libraries", cookies=ca)[1] if l["id"] < 0], "B stopping sharing removes A's copy too")
pa = db.row("SELECT * FROM peers")
check(pa["remote_state"] == "revoked_by_remote", "A shows 'Harbor stopped sharing' once")
st, r = req(BASE_A, "/api/sharing/peers/%d/dismiss" % pa["id"], "POST", {}, cookies=ca)
check(st == 200 and db.row("SELECT remote_state FROM peers")["remote_state"] == "ok", "A dismisses it")
errs = [r for r in CAP.records if r.levelno >= logging.ERROR]
check(not errs, "no ERROR / traceback in A's log (%s)" % [e.getMessage()[:80] for e in errs])

# ---- remove the last library when the other side already revoked us: 403 is treated as done
with db.tx() as c:
    c.execute("DELETE FROM peers")
    c.execute("DELETE FROM remote_items"); c.execute("DELETE FROM remote_libraries")
CAP.records.clear()
# fabricate: a peer pointing at B whose B-side row is not active -> /leave answers 403
st, c3 = req(BASE_B, "/api/sharing/codes", "POST", {"libraries": [b_libs["Harbor Films"]], "perms": "stream"}, cookies=cb)
st, acc3 = req(BASE_A, "/api/sharing/accept", "POST", {"url": BASE_B, "code": c3["code"], "confirm": True, "my_url": BASE_A}, cookies=ca)
check(st == 200, "A re-adds one of B's libraries (%s)" % detail(acc3)[:80])
pid = db.row("SELECT id FROM peers")["id"]
st, shb = req(BASE_B, "/api/sharing", cookies=cb)
req(BASE_B, "/api/sharing/peers/%d/stop" % shb["peers"][0]["id"], "POST", {}, cookies=cb)      # B's row for A is now revoked
wait(lambda: db.row("SELECT remote_state FROM peers")["remote_state"] == "revoked_by_remote", 15)
st, rr = req(BASE_A, "/api/libraries", cookies=ca)
# libraries went with the notice, so put one back by hand to exercise the 403 on leave
with db.tx() as c:
    c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count) VALUES(?,?,?,?,0)", (pid, 1, "Ghost", "movies"))
    c.execute("UPDATE peers SET remote_state='ok', status='active', direction='incoming' WHERE id=?", (pid,))
rlid = db.row("SELECT id FROM remote_libraries")["id"]
CAP.records.clear()
st, r = req(BASE_A, "/api/sharing/remote/%d" % rlid, "DELETE", cookies=ca)
errs = [r for r in CAP.records if r.levelno >= logging.ERROR]
check(st == 200 and not errs, "a leave notice refused with 403 is done quietly, no traceback (%s)" % [e.getMessage()[:80] for e in errs])

# ================================================================ repair on upgrade
section("upgrade repair: the 2.7.0 stuck rows come back")
with db.tx() as c:
    c.execute("DELETE FROM remote_items"); c.execute("DELETE FROM remote_libraries"); c.execute("DELETE FROM peer_grants")
    c.execute("UPDATE peers SET status='revoked', direction='incoming', remote_state='ok' WHERE id=?", (pid,))
    c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count) VALUES(?,?,?,?,0)", (pid, 7, "Films", "movies"))
fixed = fed.repair_peers()
r1 = db.row("SELECT * FROM peers WHERE id=?", (pid,))
check(r1["status"] == "active" and r1["direction"] == "incoming" and fixed, "revoked-but-still-sharing-to-me row is active again (the VM row)")
check(fed.repair_peers() == [], "running the repair again changes nothing")
with db.tx() as c:
    c.execute("UPDATE peers SET remote_state='revoked_by_remote', direction='outgoing' WHERE id=?", (pid,))
fed.repair_peers()
check(db.row("SELECT COUNT(*) n FROM remote_libraries")["n"] == 0 and db.row("SELECT remote_state FROM peers")["remote_state"] == "revoked_by_remote",
      "libraries still listed from a server that stopped sharing are removed, the notice stays (the GPU row)")

# ================================================================ unreachable = red
section("unreachable is the only red")
with db.tx() as c:
    c.execute("DELETE FROM remote_libraries")
    c.execute("UPDATE peers SET status='active', direction='incoming', remote_state='ok' WHERE id=?", (pid,))
    c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count) VALUES(?,?,?,?,0)", (pid, 7, "Films", "movies"))
proc_b.terminate()
proc_b.wait(timeout=15)
fed.check_health(pid)
h = fed.list_remote_libraries()[0]["health"]
check(h["state"] == "offline" and "reach" in h["reason"], "when the server is down the dot is red with a reason (%s)" % h)
with db.tx() as c:
    c.execute("UPDATE peers SET remote_state='ok' WHERE id=?", (pid,))
check(fed.list_remote_libraries()[0]["health"]["state"] == "online", "...and a healthy state is green")

# ================================================================ static checks on the web app
section("web app source")
js = (ROOT / "app/static/app.js").read_text()
check("LIBS.filter(l => !l.is_remote).map" in js, "the library picker lists this server's own libraries only")
check('data-edit="${p.id}"' in js and "/grants" in js, "an Edit button per shared server")
check("accountDownloads(v).catch(() => {}).then(() => accountExtras(v))" in js, "devices and activity come last on the Account page")
check("stopped: \"stop\"" in js, "the dot has a grey 'stopped' state")
check("Math.round(s)" in js, "agoShort rounds (no 0.267s ago)")

proc_b.kill() if proc_b.poll() is None else None
print()
if fails:
    print("FAILED: %d" % len(fails))
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
