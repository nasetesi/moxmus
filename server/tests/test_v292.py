"""2.9.2: an open Direct Play request holds background work for as long as it is open (not for 20 s), the HDR
check of 4K films waits for a quiet server and goes slowly, and /api/activity reports it."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v292-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_TMDB_KEY", None)
from app import auth, db, preload, server, transcode, version  # noqa: E402
from app import hdr as hdrmod  # noqa: E402

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


def reset():
    preload._direct_open.clear()
    preload._direct_until = 0.0
    preload._last_busy[0] = time.time() - 3600
    preload._hdr_next[0] = 0.0
    preload._hdr_count["v"] = None
    for k in list(transcode._sessions):
        transcode._sessions.pop(k, None)


print("2.9.2 Direct Play holds background work while its request is open")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 2), "version is 2.9.2 or later (%s)" % version.__version__)
reset()
check(preload.busy() is False, "nothing playing: not busy")
tok = preload.direct_begin()
check(preload.busy() is True, "a Direct Play request is open: busy")
# the 2026-12-01 case: the request has been waiting on the share for longer than the old 20 s hold
preload._direct_until = time.time() - 100
preload._direct_open[tok] = time.time() - 120
check(preload.busy() is True, "still busy two minutes into a request that has sent nothing (was: free again after 20 s)")
check(preload.quiet_for() < 1, "and the quiet clock is reset by it")
preload._direct_open[tok] = time.time() - preload.DIRECT_OPEN_S - 1
check(preload.busy() is False, "a request with no progress for DIRECT_OPEN_S no longer holds (so one that is never closed cannot block for ever)")
preload.direct_touch(tok)
check(preload.busy() is True, "progress renews it")
preload.direct_end(tok)
check(preload.busy() is False and not preload._direct_open, "the end of the request frees it at once")
preload.direct_end(tok); preload.direct_touch(tok); preload.direct_end(None)
check(not preload._direct_open, "ending twice, or touching after the end, is harmless")
a, b = preload.direct_begin(), preload.direct_begin()
preload.direct_end(a)
check(a != b and preload.busy() is True, "two requests: busy until both are over")
preload.direct_end(b)
for _ in range(80):
    preload._direct_open[preload.direct_begin()] = time.time() - preload.DIRECT_OPEN_S - 5
preload.direct_begin()
check(preload.direct_open_count() == 1 and len(preload._direct_open) <= 66, "abandoned requests do not count and are cleared out as new ones arrive (%d kept)" % len(preload._direct_open))
reset()

print("2.9.2 the file route")
db.migrate()
auth.create_user("admin", "TestPass14!", is_admin=True)
U = {"id": 1, "is_admin": 1}
NOADMIN = {"id": 2, "is_admin": 0}
film = Path(TMP) / "film.mkv"
film.write_bytes(b"x" * (3 * 1024 * 1024 + 17))
now = int(time.time())
with db.tx() as c:
    c.execute("INSERT INTO libraries(id,name,kind,path,scan_interval_h,created_at,sort_order) VALUES(1,'Movies','movies',?,0,?,1)", (TMP, now))
    c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,duration,probed,pix_fmt) "
              "VALUES(101,1,?,?,?,?,?,2020,3840,2160,8000000,1,1,?,7200,1,'yuv420p10le')", (str(film), "video", "movie", "Film", "film", now))
    c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,duration,probed,pix_fmt,hdr_type) "
              "VALUES(102,1,?,?,?,?,?,2020,3840,2160,8000000,1,1,?,7200,1,'yuv420p10le','hdr10')", (str(film) + ".gone", "video", "movie", "Done", "done", now))
    c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,duration,probed,pix_fmt) "
              "VALUES(103,1,?,?,?,?,?,2020,1920,1080,8000000,1,1,?,7200,1,'yuv420p')", (str(film) + ".hd", "video", "movie", "HD", "hd", now))


class Req:
    def __init__(self, rng=None):
        self.headers = {"range": rng} if rng else {}


seen = {}
orig_size = os.path.getsize
def slow_getsize(p):
    seen["busy_during_getsize"] = preload.busy()
    seen["open_during_getsize"] = len(preload._direct_open)
    return orig_size(p)
os.path.getsize = slow_getsize
try:
    resp = server.direct_file(101, Req(), 0, u=U)
finally:
    os.path.getsize = orig_size
check(seen.get("open_during_getsize") == 1 and seen.get("busy_during_getsize") is True, "the request is registered before the share is touched")
check(len(preload._direct_open) == 1, "it stays registered while the response is waiting to be read")
import asyncio

async def drain(r, n=None):
    got = 0
    it = r.body_iterator
    async for chunk in it:
        got += len(chunk)
        if n and got >= n:
            await it.aclose()
            break
    return got

n = asyncio.run(drain(resp))
check(n == film.stat().st_size, "the whole file is served (%d bytes)" % n)
check(not preload._direct_open, "reading it to the end ends the hold")
resp = server.direct_file(101, Req("bytes=0-"), 0, u=U)
asyncio.run(drain(resp, 1024 * 1024))
check(not preload._direct_open, "a viewer who leaves part-way ends it too")
r416 = server.direct_file(101, Req("bytes=999999999-"), 0, u=U)
check(r416.status_code == 416 and not preload._direct_open, "a range past the end holds nothing")
for label, call in (("a missing file", lambda: server.direct_file(102, Req(), 0, u=U)),
                    ("a title that does not exist", lambda: server.direct_file(999, Req(), 0, u=U)),
                    ("a download by a non-admin", lambda: server.direct_file(101, Req(), 1, u=NOADMIN))):
    try:
        call()
        check(False, "%s is refused" % label)
    except Exception as e:
        check(getattr(e, "status_code", 0) in (403, 404) and not preload._direct_open, "%s is refused (%s) and holds nothing" % (label, getattr(e, "status_code", "?")))
resp = server.direct_file(101, Req(), 1, u=U)
check("attachment" in resp.headers.get("content-disposition", ""), "an admin download still gets its file name")
asyncio.run(drain(resp))
reset()

print("2.9.2 the HDR check waits for a quiet server and goes slowly")
calls = []
orig_classify, orig_store = hdrmod.classify_path, hdrmod.store
hdrmod.classify_path = lambda path, frames=True: (calls.append(path) or {"kind": "sdr", "reason": "test"})
hdrmod.store = lambda item_id, result: None
try:
    preload._last_busy[0] = time.time() - 30
    check(preload._do_one_hdr() is False and calls == [], "30 s after the last stream: it does not touch the share")
    preload._last_busy[0] = time.time() - preload.HDR_QUIET_S - 1
    check(preload._do_one_hdr() is True and len(calls) == 1, "after HDR_QUIET_S of quiet: one film is checked")
    check(preload._do_one_hdr() is False and len(calls) == 1, "the next one is not checked straight away")
    preload._hdr_next[0] = time.time() - 1
    check(preload._do_one_hdr() is True and len(calls) == 2, "but it is after HDR_EVERY_S")
    preload._hdr_next[0] = 0
    tok = preload.direct_begin()
    preload._last_busy[0] = time.time() - 3600
    check(preload._do_one_hdr() is False and len(calls) == 2, "an open Direct Play request stops it")
    preload.direct_end(tok)
    check(preload._do_one_hdr() is False, "and it waits for quiet again afterwards")
finally:
    hdrmod.classify_path, hdrmod.store = orig_classify, orig_store
check(preload.HDR_QUIET_S >= 120 and preload.HDR_EVERY_S >= 5, "the waits are minutes and seconds, not 0.6 s")
reset()

print("2.9.2 /api/activity reports it")
st = preload.hdr_status()
check(st and st["kind"] == "hdr" and st["total"] == 2 and st["left"] == 1 and st["done"] == 1, "one of two 4K 10-bit films still to check (%s)" % st)
check(st["state"] == "running", "quiet server: running")
preload._last_busy[0] = time.time() - 60
st = preload.hdr_status()
check(st["state"] == "waiting" and 100 < st["resumes_in_s"] <= preload.HDR_QUIET_S, "a minute after a stream: waiting, with the time left (%s)" % st)
tok = preload.direct_begin()
check(preload.hdr_status()["state"] == "paused", "while something plays: paused")
preload.direct_end(tok)
act = server.activity(u=U)
check(act.get("background") and act["background"][0]["kind"] == "hdr" and act["active"] is False,
      "/api/activity lists it under background and does not call the server active for it")
check(set(act) >= {"active", "scans", "metadata", "artwork", "background", "now"}, "the answer keeps every other field")
with db.tx() as c:
    c.execute("UPDATE items SET hdr_type='sdr' WHERE id=101")
preload._hdr_count["v"] = None
check(preload.hdr_status() is None and server.activity(u=U)["background"] == [], "nothing left to check: nothing is listed")

print("2.9.2 the web app")
js = (ROOT / "app/static/app.js").read_text()
a = js.index("function bgText(b) {")
b = js.index("// ---- live activity:")
node = shutil.which("node")
if not node:
    check(False, "node is on PATH")
else:
    src = "const nf = (n) => (+n || 0).toLocaleString('en-US');\n" + js[js.index("function fmtEta(s) {"):js.index("function scanText(st, withName) {")] + js[a:b] + \
        "\nconsole.log(JSON.stringify([bgText({kind:'hdr',state:'running',done:1191,total:1345}), bgText({kind:'hdr',state:'paused',done:5,total:9}), " \
        "bgText({kind:'hdr',state:'waiting',done:5,total:9,resumes_in_s:150}), bgText({kind:'hdr',state:'waiting',done:5,total:9,resumes_in_s:20}), bgText({kind:'other'}), bgText(null)]));\n"
    r = subprocess.run([node, "-e", src], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "bgText runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    if r.returncode == 0:
        import json
        o = json.loads(r.stdout)
        check(o[0] == "Checking 4K films for HDR &mdash; 1,191 / 1,345", "running: %s" % o[0])
        check(o[1].endswith("paused while something is playing"), "paused says why")
        check("resumes in" in o[2] and "min" in o[2] and o[3].endswith("resumes in a moment"), "waiting says when (%s | %s)" % (o[2], o[3]))
        check(o[4] == "" and o[5] == "", "an unknown kind shows nothing")
check("ME && ME.is_admin && (d.background || [])[0]" in js, "the top indicator shows it to admins when nothing else is running")
check("const bgs = (act.background || []).filter(b => bgText(b));" in js, "Settings > Scans has a Background check panel")

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
