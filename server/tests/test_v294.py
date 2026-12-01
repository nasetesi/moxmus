"""2.9.4: a Settings switch for "play from the faster share", and playback requests for a title on a share
that has stopped answering are refused at once instead of holding a worker thread."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v294-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_TMDB_KEY", None)
from app import auth, db, preload, server, settings, sharehealth, titles, version  # noqa: E402

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.4 the Settings switch")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 4), "version is 2.9.4 or later (%s)" % version.__version__)
db.migrate()
auth.create_user("admin", "TestPass14!", is_admin=True)
U = {"id": 1, "is_admin": 1, "username": "admin"}
now = int(time.time())
film = Path(TMP) / "lib1" / "film.mkv"
film.parent.mkdir(parents=True)
film.write_bytes(b"x" * (2 * 1024 * 1024))
with db.tx() as c:
    c.execute("INSERT INTO shares(id,name,kind,remote,mount_point,created_at,allow_write) VALUES(1,'Secondary Server','smb','//secondary/main','',?,0)", (now,))
    c.execute("INSERT INTO shares(id,name,kind,remote,mount_point,created_at,allow_write) VALUES(2,'Primary Server','smb','//primary/main','',?,0)", (now,))
    c.execute("INSERT INTO shares(id,name,kind,remote,mount_point,created_at,allow_write) VALUES(3,'Unused','smb','//x/y','',?,0)", (now,))
    for lid, name, sid, so in [(2, "Primary Movies", 2, 1), (1, "Secondary Movies", 1, 2), (7, "Local", None, 3)]:
        c.execute("INSERT INTO libraries(id,name,kind,path,share_id,scan_interval_h,created_at,sort_order) VALUES(?,?,'movies',?,?,0,?,?)",
                  (lid, name, TMP + "/lib%d" % lid, sid, now, so))
    for iid, lib in ((101, 1), (102, 2), (107, 7)):
        c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,vcodec,acodec,duration) "
                  "VALUES(?,?,?,?,?,?,?,2020,1920,1080,8000000,?,1,?,'h264','aac',7200)",
                  (iid, lib, str(film) if lib == 1 else "%s/lib%d/film.mkv" % (TMP, lib), "video", "movie", "Film", "film", 2 * 1024 * 1024, now))

def health(lid, st):
    sharehealth._state[lid] = {"state": st, "reason": "test", "ms": 5, "checked_at": time.time()}

health(1, "online"); health(2, "online")
sharehealth._speed = {1: {"mbps": 260.3, "at": time.time()}, 2: {"mbps": 44.0, "at": time.time()}}
g = server.get_playback_source(u=U)
check(g["prefer_fast_share"] is True, "on by default")
check([(x["name"], x["mbps"], x["speed"]) for x in g["shares"]] == [("Primary Server", 44.0, "medium"), ("Secondary Server", 260.3, "fast")],
      "it lists the shares that hold libraries, with their measured speed (%s)" % [(x["name"], x["mbps"], x["speed"]) for x in g["shares"]])
sharehealth._speed = {1: {"mbps": 260.3, "at": time.time()}}
g = server.get_playback_source(u=U)
check([x for x in g["shares"] if x["name"] == "Primary Server"][0]["mbps"] is None and [x for x in g["shares"] if x["name"] == "Primary Server"][0]["speed"] is None,
      "a share that has not been measured says so")
sharehealth._speed = {1: {"mbps": 260.3, "at": time.time()}, 2: {"mbps": 44.0, "at": time.time()}}
check(titles.lib_rank()[1] < titles.lib_rank()[2], "on: the faster share ranks first")
r = server.put_playback_source({"prefer_fast_share": False}, u=U)
check(r["prefer_fast_share"] is False and settings.get("prefer_fast_share") == "0" and server.get_playback_source(u=U)["prefer_fast_share"] is False,
      "turning it off is saved")
check(titles.lib_rank()[2] < titles.lib_rank()[1], "off: the library order decides")
server.put_playback_source({"prefer_fast_share": True}, u=U)
check(settings.get("prefer_fast_share") == "1" and titles.lib_rank()[1] < titles.lib_rank()[2], "and on again")
src = (ROOT / "app/server.py").read_text()
a = src.index('@app.get("/api/settings/playback-source")')
check("auth.require_admin" in src[a:a + 200] and "auth.require_admin" in src[src.index('@app.put("/api/settings/playback-source")'):][:200],
      "both are admin only")
js = (ROOT / "app/static/app.js").read_text()
check('api("/api/settings/playback-source")' in js and 'id="pf-on"' in js and "Play from the faster share" in js, "Settings > Libraries has the switch")
check("pf.shares.length > 1" in js, "it is only shown when there is more than one share to choose between")

print("2.9.4 a share that has stopped answering")


class Req:
    def __init__(self, rng=None):
        self.headers = {"range": rng} if rng else {}


touched = []
orig_size, orig_exists = os.path.getsize, os.path.exists
os.path.getsize = lambda p: (touched.append(("getsize", p)) or orig_size(p))
def _exists(p):
    if str(p).endswith("film.mkv"):
        touched.append(("exists", p))
    return orig_exists(p)
os.path.exists = _exists
try:
    health(1, "stuck")
    preload._direct_open.clear()
    t0 = time.time()
    try:
        server.direct_file(101, Req(), 0, u=U)
        check(False, "Direct Play on a stuck share is refused")
    except Exception as e:
        check(getattr(e, "status_code", 0) == 503 and "not answering" in str(getattr(e, "detail", "")), "Direct Play on a stuck share is refused with 503 and a reason")
        check((getattr(e, "headers", None) or {}).get("Retry-After") == "30", "it says when to try again")
    check(time.time() - t0 < 1 and not touched, "at once, and without touching the share (%s)" % touched)
    check(not preload._direct_open, "and it leaves no Direct Play hold behind")
    try:
        server.hls_playlist(101, "720p", Req(), u=U)
        check(False, "a transcode on a stuck share is refused")
    except Exception as e:
        check(getattr(e, "status_code", 0) == 503 and not touched, "a transcode on a stuck share is refused the same way (%s)" % getattr(e, "status_code", "?"))
    for st in ("online", "slow", "checking"):
        health(1, st)
        del touched[:]
        resp = server.direct_file(101, Req(), 0, u=U)
        check(resp.status_code == 200 and touched, "a share that is %s plays as before" % st)
        try:
            resp.body_iterator.close() if hasattr(resp.body_iterator, "close") else None
        except Exception:
            pass
        preload._direct_open.clear()
    health(1, "offline")
    del touched[:]
    try:
        server.direct_file(101, Req(), 0, u=U)
        code = 200
    except Exception as e:
        code = getattr(e, "status_code", 0)
    check(code == 200 and touched, "an offline share is left to the existing checks (the file is looked for as before)")
    preload._direct_open.clear()
    del touched[:]
    resp = server.direct_file(107, Req(), 0, u=U) if orig_exists(TMP + "/lib7/film.mkv") else None
    health(2, "stuck")
    health(1, "online")
    resp = server.direct_file(101, Req(), 0, u=U)
    check(resp.status_code == 200, "another share being stuck does not affect this one")
    preload._direct_open.clear()
finally:
    os.path.getsize, os.path.exists = orig_size, orig_exists
check(server._refuse_if_share_stuck({"library_id": 7}) is None and server._refuse_if_share_stuck({"library_id": 999}) is None and server._refuse_if_share_stuck({}) is None,
      "a local folder, an unknown library or no library is never refused")
body = src[src.index("def hls_playlist("):src.index("def _hls_session(")]
check(body.index("_refuse_if_share_stuck(it)") < body.index('if not os.path.exists(it["path"]):'), "the playlist route checks before it looks for the file")
d = src[src.index("def direct_file("):src.index("def _direct_done(")]
check(d.index("_refuse_if_share_stuck(it)") < d.index("_range_response("), "the file route checks before it opens the file")

print("2.9.4 the offline-download test no longer depends on the machine")
t20 = (ROOT / "tests/test_v20.py").read_text()
check('j["encoder"] in ("cpu", "nvenc", "vaapi", "qsv")' in t20 and 'j["encoder"] == "cpu"' not in t20, "test_v20 accepts whichever encoder this machine has")

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
