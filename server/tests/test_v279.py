"""2.7.9: a shared segment request is parsed from the file name, not from every digit in it.

2.7.8 and before read 'seg232.m4s' as segment 2324 ('m4s' has a 4), 'seg0.m4s' as 4 and 'seg50.m4s' as 504, so every shared
HEVC (fMP4) stream asked the sharing server for segments 10x too far ahead: ffmpeg restarted far into the file, the viewer
stuttered, and a late resume went past the end of the title (404). MPEG-TS names ('seg232.ts') were never affected.

    PYTHONPATH=<site with fastapi, requests, uvicorn> python3 tests/test_v279.py

Needs ffmpeg with libx265 for the end-to-end part (skipped with a note if it is missing). Made-up data only; 127.0.0.1 only.
"""
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v279-")
os.environ["MS_DATA_DIR"] = TMP + "/data"

from fastapi import HTTPException  # noqa: E402
from app import fed  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def section(t):
    print(t, flush=True)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 9), "version is 2.7.9 or later (%s)" % __version__)

# ------------------------------------------------------------------ the name parser
section("parse_part_name")
P = fed.parse_part_name
check(P("seg0.m4s") == ("seg", 0, "m4s"), "seg0.m4s -> 0 (2.7.8 gave 4)")
check(P("seg16.m4s") == ("seg", 16, "m4s"), "seg16.m4s -> 16 (2.7.8 gave 164)")
check(P("seg50.m4s") == ("seg", 50, "m4s"), "seg50.m4s -> 50 (2.7.8 gave 504)")
check(P("seg232.m4s") == ("seg", 232, "m4s"), "seg232.m4s -> 232 (2.7.8 gave 2324)")
check(P("seg232.ts") == ("seg", 232, "ts"), "seg232.ts -> 232 (the .ts case was always right)")
check(P("seg7.ts") == ("seg", 7, "ts"), "seg7.ts -> 7")
check(P("seg232.m4s?audio=0&x=4") == ("seg", 232, "m4s"), "a query string on the name is dropped")
check(P("a/b/seg5.ts") == ("seg", 5, "ts"), "only the last path piece counts")
check(P("init.mp4") == ("init", None, "mp4"), "init.mp4 is an init segment")
check(P("init232.mp4") == ("init", None, "mp4"), "init232.mp4 is an init segment")
check(P("init.mp4?audio=0") == ("init", None, "mp4"), "init.mp4?audio=0 is an init segment")
for bad in ("seg.m4s", "seg12.exe", "seg12", "seg-1.ts", "seg1x2.ts", "segment4.ts", "xseg4.ts", "init.m4s", "initx.mp4", "", "index.m3u8", "seg123456789.ts"):
    check(P(bad) is None, "not a segment name: %r" % bad)

# ------------------------------------------------------------------ play_part with a stand-in session
section("play_part picks the right segment (stand-in session)")


class FakeSess:
    def __init__(self, nseg=300, start_seg=0):
        self.nseg = nseg
        self.start_seg = start_seg
        self.last_req = 0
        self.sid = "fake-%d" % id(self)
        self.asked = []
        self.running_flag = True

    def running(self):
        return self.running_flag

    def get_init(self, n):
        self.asked.append(("init", n))
        p = Path(TMP) / "init.mp4"
        p.write_bytes(b"INIT")
        return p

    def get_segment(self, n):
        self.asked.append(n)
        self.last_req = n
        p = Path(TMP) / ("seg%d.bin" % n)
        p.write_bytes(b"seg%d" % n)
        return p


class FakeTC:
    kicked = []

    @staticmethod
    def kickoff(s, start):
        FakeTC.kicked.append(start)


class FakeReq:
    headers = {}


def play(sess, name):
    saved = (fed.get_ticket, fed._peer_session)
    fed.get_ticket = lambda tok: {"item_id": 1, "peer_id": 1, "profile": "remux", "remote_user": "x", "jti": "j"}
    fed._peer_session = lambda t, start=0, kick=True: ({}, sess, FakeTC)
    try:
        return fed.play_part("tok", name, FakeReq())
    finally:
        fed.get_ticket, fed._peer_session = saved


s = FakeSess()
r = play(s, "seg232.m4s")
check(s.asked == [232] and r.body == b"seg232", "seg232.m4s asks the session for 232 (a start at 232)")
check(r.media_type == "video/iso.segment", ".m4s is served as video/iso.segment")
s = FakeSess()
play(s, "seg0.m4s")
check(s.asked == [0], "seg0.m4s asks for 0 (a fresh start; 2.7.8 asked for 4)")
s = FakeSess()
r = play(s, "seg232.ts")
check(s.asked == [232] and r.media_type == "video/mp2t", "seg232.ts asks for 232, served as video/mp2t")
s = FakeSess()
for i in range(20, 30):
    play(s, "seg%d.m4s" % i)
check(s.asked == list(range(20, 30)), "ten in a row each ask for their own number")
s = FakeSess()
r = play(s, "init.mp4")
check(s.asked == [("init", 0)] and r.body == b"INIT", "init.mp4 is served by get_init")
r = play(s, "init232.mp4")
check(r.body == b"INIT", "init232.mp4 is served by get_init")
for bad in ("seg12.exe", "seg.m4s", "index.m3u8", "evil"):
    try:
        play(FakeSess(), bad)
        check(False, "%r is refused" % bad)
    except HTTPException as e:
        check(e.status_code == 404, "%r is a 404" % bad)
s = FakeSess(nseg=240)
try:
    play(s, "seg2324.m4s")
    check(False, "past the end is refused")
except HTTPException as e:
    check(e.status_code == 404 and s.asked == [], "seg2324.m4s on a 240-segment title: 404, nothing started")
r = play(FakeSess(nseg=240), "seg239.m4s")
check(r.body == b"seg239", "the last segment (239 of 240) is served")
s = FakeSess()
s.running_flag = True
FakeTC.kicked.clear()
play(s, "seg3.m4s")
check(FakeTC.kicked == [], "a segment request does not re-kick a live encode")
s.running_flag = False
play(s, "seg3.m4s")
check(FakeTC.kicked == [0], "...but does when the encode is not running")

# ------------------------------------------------------------------ the far-request warning
section("journal warning for a request far from the playhead")


class Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.msgs = []

    def emit(self, rec):
        self.msgs.append(rec.getMessage())


grab = Grab()
fed.log.addHandler(grab)
fed._far_logged.clear()
s = FakeSess(start_seg=232)
s.last_req = 240
play(s, "seg241.m4s")
check(not grab.msgs, "the next segment: no warning")
play(s, "seg100.m4s")
check(len(grab.msgs) == 1 and "100" in grab.msgs[0] and "241" in grab.msgs[0], "segment 100 while at 241: one warning that names both (%s)" % (grab.msgs[:1],))
s.last_req = 241
play(s, "seg20.m4s")
check(len(grab.msgs) == 1, "a second far request within 10 s is not logged again")
fed._far_logged.clear()
fresh = FakeSess()
play(fresh, "seg5.m4s")
check(len(grab.msgs) == 1, "the very first request of a stream never warns")

# ------------------------------------------------------------------ end to end: shared HEVC fMP4 against a local test peer
section("shared HEVC fMP4 end to end (remux, real ffmpeg, local HTTP)")
have_x265 = shutil.which("ffmpeg") and b"libx265" in subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True).stdout
if not have_x265:
    print("  (skipped: ffmpeg with libx265 not found)", flush=True)
else:
    import requests
    import uvicorn
    from app import auth, db, keys, server, transcode

    db.migrate()
    keys.ensure()
    DUR = 480
    media = Path(TMP) / "media"
    media.mkdir()
    clip = media / "film.mkv"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x96:rate=12",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(DUR), "-c:v", "libx265", "-preset", "ultrafast",
                    "-x265-params", "keyint=24:min-keyint=24:scenecut=0:log-level=none", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "32k",
                    str(clip)], check=True)
    now = int(time.time())
    with db.tx() as c:
        c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", ("Films", "movies", str(media), 0, now))
        lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed, container, vcodec, "
                  "acodec, width, height, pix_fmt, mtime) VALUES(?,?, 'video','movie','Test','Test',2000,?,?,1,'matroska,webm','hevc','aac',160,96,"
                  "'yuv420p',1)", (lid, str(clip), DUR, now))
        iid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    item = db.row("SELECT * FROM items WHERE id=?", (iid,))
    transcode.remux_bounds = lambda it, probe=False: [i * 2.0 for i in range(DUR // 2)]
    transcode.remux_codec = lambda it: "hevc"

    # the sharing server's ticket check stands in for a paired peer
    fed.get_ticket = lambda tok: {"tok": tok, "peer_id": 1, "item_id": iid, "profile": "remux", "remote_user": "bob", "display": "Bob",
                                  "jti": "j-" + tok, "exp": int(time.time()) + 3600, "burn": 0}
    import socket
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        PORT = k.getsockname()[1]
    threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning"), daemon=True).start()
    base = "http://127.0.0.1:%d/api/fed/play/" % PORT
    for _ in range(100):
        try:
            requests.get("http://127.0.0.1:%d/api/health" % PORT, timeout=1)
            break
        except Exception:
            time.sleep(0.2)

    def sess_for(tok):
        pid = fed._peer_player(1, "bob", "j-" + tok)
        with transcode._slock:
            for x in transcode._sessions.values():
                if getattr(x, "player_id", "") == pid:
                    return x
        return None

    def walk(tok, first, count, label):
        """request count segments in order from `first`; return the last_req seen after each one"""
        seen = []
        for n in range(first, first + count):
            r = requests.get("%s%s/seg%d.m4s?audio=0" % (base, tok, n), timeout=90)
            if r.status_code != 200 or len(r.content) < 100:
                check(False, "%s: seg%d.m4s answered %s (%d bytes)" % (label, n, r.status_code, len(r.content)))
                return seen
            seen.append(sess_for(tok).last_req)
        return seen

    def run(tok, start, label, count=8):
        q = ("?start=%d" % start) if start else ""
        r = requests.get("%s%s/index.m3u8%s" % (base, tok, q), timeout=60)
        check(r.status_code == 200 and "#EXT-X-MAP" in r.text and ".m4s" in r.text, "%s: playlist is fMP4 (init + .m4s)" % label)
        r2 = requests.get("%s%s/init.mp4?audio=0" % (base, tok), timeout=60)
        check(r2.status_code == 200 and len(r2.content) > 100, "%s: init.mp4 served (%d bytes)" % (label, len(r2.content)))
        first = start
        seen = walk(tok, first, count, label)
        want = list(range(first, first + count))
        check(seen == want, "%s: last_req goes up by 1 each time: %s" % (label, seen))
        s = sess_for(tok)
        check(s is not None and s.start_seg == first, "%s: the encode started at %d and was not restarted (start_seg %s)" % (label, first, getattr(s, "start_seg", None)))
        return s

    s = run("fresh", 0, "fresh start at 0")
    transcode.stop_session(s.sid)
    s = run("mid", 232, "start at 232 (the 2.7.8 failure: it asked for 2324)")
    transcode.stop_session(s.sid)
    s = run("late", 118, "late resume at 118 (~4 min)")
    transcode.stop_session(s.sid)
    s = run("end", 236, "resume near the end (236 of %d)" % (DUR // 2), count=4)
    r = requests.get("%s%s/seg%d.m4s" % (base, "end", DUR // 2 + 5), timeout=30)
    check(r.status_code == 404, "a segment past the end is a 404 (%s)" % r.status_code)
    transcode.stop_session(s.sid)
    grab.msgs.clear()
    fed._far_logged.clear()
    s = run("seek", 0, "seek test", count=4)
    r = requests.get("%s%s/seg%d.m4s" % (base, "seek", 150), timeout=90)
    check(r.status_code == 200, "a real seek (seg150 after seg3) is served")
    check(any("150" in m for m in grab.msgs), "...and the journal says so (%s)" % (grab.msgs[:1],))
    transcode.stop_session(s.sid)

print("")
if fails:
    print("FAILED %d: %s" % (len(fails), "; ".join(fails)), flush=True)
    os._exit(1)
print("ALL OK", flush=True)
os._exit(0)
