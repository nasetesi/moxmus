"""2.13.1: a seek outside the buffer no longer fails once a long-running stream's first segment is gone,
a stream rebuilt after a server restart keeps whole-film rules, and a credits marker found by black
detection moves past still text cards to where the credits start to roll.

    PYTHONPATH=<site with fastapi/uvicorn/requests> python3 tests/test_v2131.py

Made-up titles only. Needs ffmpeg. No outside network.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2131-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ["MS_HTTPS"] = "off"
from app import config, db, server, skipintro, transcode, version  # noqa: E402

failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg, flush=True)
    else:
        failed += 1
        print("  FAIL", msg, flush=True)


class FakeProc:
    pid = 0

    def poll(self):
        return None


print("2.13.1 seek after a restart, credits roll")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 13, 1), "version is 2.13.1 or later (%s)" % version.__version__)

item = {"id": 5151, "title": "Example Film", "path": "/tmp/ms-v2131-missing.mkv",
        "duration": 6032, "width": 3840, "height": 2160, "vcodec": "", "media_type": "video"}


def sess(sid, full, start):
    transcode.clear_restart_guard(sid)
    s = transcode.Session(sid, item, "1080p", 0)
    shutil.rmtree(s.dir, ignore_errors=True)
    s.dir.mkdir(parents=True, exist_ok=True)
    s.full_list = full
    s.stages = ["full", "enc", "cpu"]; s.stage_i = 0; s.hw = ("vaapi", "/dev/null")
    s.proc = FakeProc()
    s.start_seg = start
    s.started_at = time.time() - 3600
    s._out_seen = False
    calls = {"start": []}
    s.start = lambda seg, **kw: calls["start"].append(seg)
    s._fallback = lambda seg, reason, hard=True: calls["start"].append(("fallback", seg))
    return s, calls


# ---- 1. the init file of a long-running encode
print("init segment after the first segment was deleted")
for full in (False, True):
    s, calls = sess("v2131-init-%d" % full, full, 992)
    for n in range(2796, 2900):                      # housekeep() has deleted 992..2795
        s.seg_path(n).write_bytes(b"x")
    (s.dir / "init992.mp4").write_bytes(b"ftyp-moov")
    s.last_req = 2836
    t0 = time.time()
    p = s.get_init(992, timeout=1)
    check(p is not None and p.name == "init992.mp4", "%s list: the running encode's init file is served (%s)"
          % ("whole-film" if full else "short", p))
    check(time.time() - t0 < 0.5 and calls["start"] == [], "...at once, and the encode is not restarted (%s)" % calls["start"])
    check(s.last_req == 2836, "...and the playhead is left alone")

s, calls = sess("v2131-init-none", False, 992)
s.last_req = 992
s.get_segment = lambda n, timeout=60: calls["start"].append(("wait", n)) or None     # the old path: wait for the first segment
check(s.get_init(992, timeout=0.3) is None and calls["start"] == [("wait", 992)],
      "a run with no output yet still waits for its first segment (%s)" % calls["start"])
s, calls = sess("v2131-init-empty", False, 992)
s.seg_path(2800).write_bytes(b"x"); s.last_req = 2836
(s.dir / "init992.mp4").write_bytes(b"")
s.get_segment = lambda n, timeout=60: None
check(s.get_init(992, timeout=0.3) is None, "an empty init file is not served")
s, calls = sess("v2131-init-dead", False, 992)
s.seg_path(2800).write_bytes(b"x"); s.last_req = 2836
(s.dir / "init992.mp4").write_bytes(b"ftyp-moov")
s.proc = None
s._handle_not_running = lambda n: calls["start"].append(("not_running", n))
s.get_segment = lambda n, timeout=60: None
s.get_init(3000, timeout=0.3)
check(calls["start"] and calls["start"][0] == ("not_running", 3000), "a stopped encode still starts a new run for the init (%s)" % calls["start"])

# ---- 2. whole-film flag on segment and init URLs
print("whole-film flag survives a rebuilt session")
q = server._player_query(0, "tv-1", surr=0, burn=0, acopy=1, full=1)
check("&full=1" in q, "a whole-film list marks its segment URLs (%s)" % q)
check("full" not in server._player_query(0, "tv-1", acopy=1), "a short list does not (%s)" % server._player_query(0, "tv-1", acopy=1))
qi = server._player_query(0, "tv-1", 0, 0, 0, 0, full=True)
check("&full=1" in qi and "&start=0" in qi, "...and its init URL (%s)" % qi)
text = transcode.playlist(item, q, None, "init.mp4" + qi, start=0)
segs = [ln for ln in text.splitlines() if ln.startswith("seg")]
check(segs and all("&full=1" in ln for ln in segs) and 'URI="init.mp4' in text and text.count("full=1") == len(segs) + 1,
      "every listed segment and the map line carry it (%d segments)" % len(segs))


class FakeSess:
    nseg = 3016
    hevc = True
    busy = False
    failed = ""
    full_list = False

    def __init__(self):
        self.f = Path(TMP) / "seg.bin"
        self.f.write_bytes(b"data")
        self.seen = []

    def get_segment(self, n):
        self.seen.append(("seg", n, self.full_list))
        return self.f

    def get_init(self, hint):
        self.seen.append(("init", hint, self.full_list))
        return self.f


real_session, real_item = server._hls_session, server._get_item
try:
    fs = FakeSess()
    server._hls_session = lambda *a, **kw: fs
    server._get_item = lambda i: dict(item, vcodec="hevc")
    r = server._hls_segment_response(5151, "1080p", 3015, 0, {"id": 1}, "tv-1", full=1)
    check(fs.full_list is True and fs.seen == [("seg", 3015, True)] and r.status_code == 200,
          "a segment request with full=1 sets whole-film rules before the segment is looked up (%s)" % fs.seen)
    fs = FakeSess()
    server._hls_session = lambda *a, **kw: fs
    server._hls_segment_response(5151, "1080p", 10, 0, {"id": 1}, "tv-1")
    check(fs.full_list is False, "a segment request without it leaves a short-list session as it is")
    fs = FakeSess()
    server._hls_session = lambda *a, **kw: fs
    r = server.hls_init(5151, "1080p.hevc",
                        0, 0, "tv-1", 0, 0, 0, 0, 0, 0, 1, {"id": 1})
    check(fs.full_list is True and fs.seen and fs.seen[0][0] == "init" and fs.seen[0][2] is True,
          "the init request does the same (%s)" % fs.seen)
finally:
    server._hls_session, server._get_item = real_session, real_item

src = (ROOT / "app" / "server.py").read_text()
check(src.count("acopy: int = 0, full: int = 0, u=Depends(auth.require_user)") >= 3,
      "the init, .m4s and .ts routes all accept full")

# the short-list rule itself is unchanged: the first entry of a short list is still refused
s, calls = sess("v2131-short-rule", False, 992)
for n in range(2796, 2900):
    s.seg_path(n).write_bytes(b"x")
s.last_req = 2836
s.running = lambda: True
check(s.get_segment(992, timeout=0.2) is None and calls["start"] == [] and s.last_req == 2836,
      "short list: a request for the deleted first entry is still refused")
s, calls = sess("v2131-full-rule", True, 992)
for n in range(2796, 2900):
    s.seg_path(n).write_bytes(b"x")
s.last_req = 2836
s.running = lambda: True
s.get_segment(992, timeout=0.2)
check(calls["start"] == [992], "whole-film list: the same request is a seek back (%s)" % calls["start"])

# ---- 3. credits roll
print("credits marker moves past still cards")
ro = skipintro.roll_offset
check(ro([], 150) is None, "moving from the start: marker stays")
check(ro([(0, 150)], 150) is None, "still for the whole probe: marker stays")
check(ro([(0.0, 2.7), (3.0, 10.1), (12.1, 18.1), (20.0, 26.4), (26.4, 94.5)], 150) == 94.5,
      "still cards with short fades, then movement: marker moves to the movement")
check(ro([(0, 4.0)], 150) is None, "four seconds of black before the roll: marker stays")
check(ro([(0, 30), (35, 60)], 150) == 60, "a five-second move between cards is not the roll")
check(ro([(0, 30), (45, 60)], 150) == 30, "fifteen seconds of movement is")
check(ro([(0, 145)], 150) is None, "movement only in the last seconds of the probe: marker stays")
pf = skipintro.parse_freeze("[freezedetect @ 0x1] lavfi.freezedetect.freeze_start: 3.237\n"
                            "[freezedetect @ 0x1] lavfi.freezedetect.freeze_duration: 2.711\n"
                            "[freezedetect @ 0x1] lavfi.freezedetect.freeze_end: 5.948\n"
                            "[freezedetect @ 0x1] lavfi.freezedetect.freeze_start: 140.5\n", 150)
check(pf == [(3.237, 5.948), (140.5, 150.0)], "freezedetect log is read, an open stretch ends with the probe (%s)" % pf)


def make(name, graph, dur):
    out = Path(TMP) / name
    cmd = [config.FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i", graph,
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=8000",
           "-t", str(dur), "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "32k", "-y", str(out)]
    subprocess.run(cmd, check=True, timeout=180)
    return str(out)


SZ = "s=320x180:r=10"
# 80 s of picture, a 20 s still text card on black, then a small box scrolling up the black screen to the end
cards = make("cards.mp4",
             "testsrc2=%s:d=80[a];color=black:%s:d=20,drawbox=x=100:y=80:w=120:h=6:color=white:t=fill[b];"
             "color=black:%s:d=40[k];color=white:s=120x6:r=10:d=40[w];[k][w]overlay=x=100:y='180-mod(t*30\\,186)'[c];"
             "[a][b][c]concat=n=3:v=1:a=0" % (SZ, SZ, SZ), 140)
t0 = time.time()
got = skipintro.detect_credits_black(cards, 140, fast=True)
print("   (detection took %.1fs, credits at %s)" % (time.time() - t0, got))
check(got is not None and 98 <= got <= 103, "still card, then a roll: credits start at the roll, not the card (%s)" % got)
flat = skipintro.parse_black_silence("[blackdetect @ 0x1] black_start:80 black_end:140 black_duration:60\n", 140, 0)
check(flat is not None and 79 <= flat <= 81, "(the black stretch itself starts at the card: %s)" % flat)

roll = make("roll.mp4",
            "testsrc2=%s:d=80[a];color=black:%s:d=60[k];color=white:s=120x6:r=10:d=60[w];"
            "[k][w]overlay=x=100:y='180-mod(t*30\\,186)'[c];[a][c]concat=n=2:v=1:a=0" % (SZ, SZ), 140)
got = skipintro.detect_credits_black(roll, 140, fast=True)
check(got is not None and 78 <= got <= 83, "a roll straight after the last scene: marker stays at the black (%s)" % got)

still = make("still.mp4", "testsrc2=%s:d=80[a];color=black:%s:d=60[b];[a][b]concat=n=2:v=1:a=0" % (SZ, SZ), 140)
got = skipintro.detect_credits_black(still, 140, fast=True)
check(got is not None and 78 <= got <= 83, "a plain black ending: marker stays at the black (%s)" % got)

real_run = skipintro.credits_roll_start
skipintro.credits_roll_start = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("probe broke"))
try:
    got = skipintro.detect_credits_black(still, 140, fast=True)
finally:
    skipintro.credits_roll_start = real_run
check(got is not None and 78 <= got <= 83, "a failed roll probe keeps the black-detection marker (%s)" % got)
check(skipintro.credits_roll_start(still, 135, 140) == 135, "too little film left to probe: unchanged")

# ---- 4. existing markers are looked at again, once
print("one-time re-check of black-detection markers")
db.migrate()
with db.tx() as c:
    c.execute("DELETE FROM meta WHERE key='credits_recheck_2131'")
    for iid, cs, method, st in ((1, 5658.2, "blackdetect", "ready"), (2, 5000.0, "chapters", "ready"),
                                (3, None, "none", "none"), (4, 4000.0, "chapters+blackdetect", "ready")):
        c.execute("INSERT INTO intro_cache(item_id, credits_start, method, status, checked_at, attempts) VALUES(?,?,?,?,?,0)",
                  (iid, cs, method, st, int(time.time())))
db.migrate()
st = {r["item_id"]: r["status"] for r in db.rows("SELECT item_id, status FROM intro_cache")}
check(st == {1: "pending", 2: "ready", 3: "none", 4: "pending"}, "black-detection credits go back to pending, others stay (%s)" % st)
with db.tx() as c:
    c.execute("UPDATE intro_cache SET status='ready' WHERE item_id IN (1,4)")
db.migrate()
st = {r["item_id"]: r["status"] for r in db.rows("SELECT item_id, status FROM intro_cache")}
check(st[1] == "ready" and st[4] == "ready", "the re-check runs once, not at every start")

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d fail(s)" % failed)
sys.exit(1 if failed else 0)
