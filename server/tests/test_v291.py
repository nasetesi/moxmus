"""2.9.1: the web player asks for a playlist of the whole film (full=1), so its clock is the film's clock,
and the server honours a seek back on such a stream instead of refusing it."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import transcode, version

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.1 seeking back in the web player")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 1), "version is 2.9.1 or later (%s)" % version.__version__)

item = {"id": 4243, "title": "The Isolate Thief", "path": "/tmp/ms-v291-missing.mkv",
        "duration": 5760, "width": 3840, "height": 2160, "vcodec": "", "media_type": "video"}


class _Proc:
    pid = 0
    def poll(self):
        return None
    def wait(self, timeout=None):
        return 0
    def kill(self):
        pass
    def terminate(self):
        pass


def live(sid, full):
    """A session whose ffmpeg is running from segment 929 (the viewer skipped forward), nothing on disk."""
    transcode.clear_restart_guard(sid)
    s = transcode.Session(sid, item, "1080p", 0)
    s.proc = _Proc()
    s.start_seg = 929
    s.last_req = 946
    s.started_at = time.time()
    s.stages = ["cpu"]
    s.stage_i = 0
    s.paused = False
    if full:
        s.full_list = True
    starts = []
    def start(n, **kw):
        starts.append(n)
        s.start_seg = n
        s.started_at = time.time()
    s.start = start
    s._resume_if_needed = lambda: None
    return s, starts


# the case from the server log on 2026-12-01: "ignoring backward segment 714 (start 929 last_req 946)"
s, starts = live("v291-old", False)
check(s._should_ignore_backward(714) is True, "a playlist that starts at the playhead: an earlier segment is still a stray request")
r = s.get_segment(714, timeout=0.3)
check(r is None and starts == [], "... it is refused and ffmpeg is left alone, as before (Android player, Roku)")
check(s.last_req == 946, "... and the playhead does not move")

s, starts = live("v291-full", True)
check(s._should_ignore_backward(714) is False and s._should_ignore_backward(0) is False, "a whole-film playlist: an earlier segment is a seek back")
s.get_segment(714, timeout=0.3)
check(starts == [714], "ffmpeg is restarted at the segment asked for (%s)" % starts)
check(s.last_req == 714, "the playhead follows the seek")
check(s._clamp_start(0) == 0 and s._clamp_start(300) == 300, "going back to the very beginning is allowed too")

s, starts = live("v291-full-near", True)
s.get_segment(925, timeout=0.3)
check(starts == [925], "a short step back that is not on disk restarts there too (%s)" % starts)

s, starts = live("v291-full-fwd", True)
s.get_segment(931, timeout=0.3)
check(starts == [], "the next segments of a running encode do not restart anything")
s.get_segment(2000, timeout=0.3)
check(starts == [2000], "a skip forward restarts as it always did")

# three seeks back in a row are not the restart loop the 2.6.5 guard is for (2.8.9 rule)
s = transcode.Session("v291-guard", item, "1080p", 0)
transcode.clear_restart_guard("v291-guard")
for seg in (929, 714, 300):
    s.start_seg = seg
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is False, "three seeks in a row are not rate-limited")

# ---- the playlist
full = transcode.playlist(item, "?p=1", None, None, start=0)
part = transcode.playlist(item, "?p=1", None, None, start=714)
check("#EXT-X-MEDIA-SEQUENCE:0" in full and "seg0.ts?p=1" in full and "seg714.ts?p=1" in full and "seg2879.ts?p=1" in full,
      "start=0 lists every segment of the film")
check("#EXT-X-MEDIA-SEQUENCE:714" in part and "seg713.ts" not in part and "seg714.ts?p=1" in part,
      "start=714 still lists from the playhead (unchanged for the apps)")

# ---- wiring
srv = (ROOT / "app/server.py").read_text()
a = srv.index("def hls_playlist(")
b = srv.index("def _hls_session(")
body = srv[a:b]
check("full: int = 0" in body, "the playlist request takes full=")
check(body.index("s.full_list = True") < body.index("transcode.kickoff(s, play_start)"), "the session is marked before ffmpeg is started")
k = body.index("transcode.kickoff(s, play_start)")
check(body.index("if full:\n        play_start = 0") > k, "ffmpeg starts at start=, then the list is written from 0")
check("start=play_start)" in body[k:], "the playlist is built from play_start")
js = (ROOT / "app/static/app.js").read_text()
st = js[js.index("function startStream(mode, at) {"):js.index("function netPlan(st) {")] if "function netPlan(st) {" in js else js
check('const fullList = it.id > 0;' in st, "local titles ask for the whole-film list; shared-server titles do not")
check('${fullList ? "&full=1" : ""}`;' in st, "full=1 is on the playlist URL")
check('P.subBase = (mode === "direct" || fullList) ? 0 : (at || 0);' in st, "subtitles use the film clock for a whole-film list")
check("startPosition: at || 0" in st, "hls.js starts at the film position (which is now also the list position)")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
