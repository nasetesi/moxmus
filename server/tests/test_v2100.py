"""2.10.0: a healthy transcode is not called stalled once housekeep() has deleted its first segments,
and a request for a deleted segment behind the playhead is a seek (full list) (or refused when it is the first entry of a short list)."""
import shutil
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


class FakeProc:
    pid = 0
    def poll(self):
        return None


print("2.10.0 false stall after old segments are deleted")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 10, 0), "version is 2.10.0 or later (%s)" % version.__version__)

item = {"id": 4243, "title": "The Long Walk", "path": "/tmp/ms-v2100-missing.mkv",
        "duration": 7200, "width": 3840, "height": 2160, "vcodec": "", "media_type": "video"}


def sess(sid, full):
    transcode.clear_restart_guard(sid)
    s = transcode.Session(sid, item, "1080p", 0)
    shutil.rmtree(s.dir, ignore_errors=True)
    s.dir.mkdir(parents=True, exist_ok=True)
    s.full_list = full
    s.stages = ["full", "enc", "cpu"]; s.stage_i = 0; s.hw = ("vaapi", "/dev/null")
    s.proc = FakeProc()
    s.start_seg = 0
    s.started_at = time.time() - 1200          # twenty minutes in
    s._out_seen = False
    calls = {"start": [], "fallback": []}
    s.start = lambda seg, **kw: calls["start"].append(seg)
    def fb(seg, reason, hard=True):            # like the real one: a new run starts now (2.12.4: hard flag)
        calls["fallback"].append((seg, reason))
        s.started_at = time.time()
    s._fallback = fb
    return s, calls


def touch(s, a, b):
    for n in range(a, b + 1):
        s.seg_path(n).write_bytes(b"x")


# ---- the run made 0..700, the viewer is at 615, housekeep deleted everything below 575
s, calls = sess("v2100-short", False)
check(s._has_output() is False, "a run with no segment yet has no output")
touch(s, 575, 700)
s.last_req = 615
check(s._has_output() is True, "segments at the playhead count as output although segment 0 is gone")
for f in list(s.dir.glob("seg*")):
    f.unlink()
check(s._has_output() is True, "and it stays true for the run")
touch(s, 575, 700)
check(transcode.is_runaway(s) is False, "such a session is not a runaway")

got = s.get_segment(0, timeout=0.3)
check(got is None, "short list: a request for the list's first segment, long deleted, is refused")
check(calls["fallback"] == [], "short list: the video card is not blamed (%r)" % calls["fallback"])
check(calls["start"] == [], "short list: ffmpeg is not restarted (%r)" % calls["start"])
check(s.last_req == 615, "short list: the playhead is not moved back (%d)" % s.last_req)

got = s.get_segment(1, timeout=0.3)
check(got is None and calls["start"] == [] and s.last_req == 615, "short list: the same for the segment next to the first")
got = s.get_segment(300, timeout=0.3)
check(calls["start"] == [300] and calls["fallback"] == [], "short list: a deleted segment further in is a seek back: ffmpeg restarts there, card not blamed (%r)" % calls)
calls["start"].clear(); s.last_req = 615

got = s.get_segment(616, timeout=0.3)
check(got == s.seg_path(616), "a segment that is there is still served")

# a segment just past the tip is waited for, not blamed on the card
got = s.get_segment(701, timeout=0.3)
check(got is None and calls["fallback"] == [], "waiting for the next segment does not blame the card either")

# ---- same state, whole-film list: the request is the viewer seeking back
s, calls = sess("v2100-full", True)
touch(s, 575, 700)
s.last_req = 615
got = s.get_segment(300, timeout=0.3)
check(calls["start"] == [300], "full list: a deleted segment behind the playhead restarts ffmpeg there (%r)" % calls["start"])
check(calls["fallback"] == [], "full list: the video card is not blamed (%r)" % calls["fallback"])

# ---- a run that really made nothing is still caught
s, calls = sess("v2100-dead", False)
# 2.12.4 (MS-120): the limit is stall_limit() (45 s for a 4K source or a busy GPU), and a slow run only moves
# when the CPU is free; the stall itself is still caught.
s.started_at = time.time() - (s.stall_limit() + 5)
s.last_req = 0
_real_load = transcode.cpu_load
transcode.cpu_load = lambda: 0.0
s.get_segment(0, timeout=0.3)
transcode.cpu_load = _real_load
check(len(calls["fallback"]) >= 1 and "no output" in calls["fallback"][0][1], "a run with no output after %ds still falls back" % s.stall_limit())

# ---- start() clears the mark for the next run
s, calls = sess("v2100-reset", False)
src = Path(transcode.__file__).read_text()
i = src.index("    def start(self, seg, seek=False):"); j = src.index("\n    def ", i + 10)
check("self._out_seen = False" in src[i:j], "start() begins every run with no output noted")

# ---- TV film page: Down from the "ways" row lands on the first main button
js = (ROOT / "app" / "static" / "app.js").read_text()
i = js.index("  move(dir) {"); mv = js[i:i + 1600]
check('cur.closest(".ways-row")' in mv and '#view .main-actions' in mv and "items.find((el) => main.contains(el))" in mv,
      "TV: Down from the ways row focuses the first button of the main row")
check(mv.index(".ways-row") < mv.index("acctMenuOpen"), "that rule runs before the general nearest-button search")
check('<div class="actions main-actions">' in js and js.index('id="play">') < js.index('id="watched">'),
      "Play (or Resume) is the first button of the main row")

# ---- service worker leaves media to the browser (MS-109)
from app import server
sw = server.service_worker().body.decode()
f = sw[sw.index("addEventListener('fetch'"):]
i_media = f.index("e.request.headers.has('range')"); i_api = f.index("u.pathname.startsWith('/api/')")
check(i_media < i_api, "service worker: range and media requests return before the /api/ rule")
check("destination==='video'" in f and "destination==='audio'" in f, "service worker: video and audio elements are left alone")
check(r"/^\/api\/items\/-?\d+\/file$/.test(u.pathname)) return;" in f, "service worker: /api/items/<id>/file is left alone (also a shared title, negative id)")
check("e.respondWith(fetch(e.request,{cache:'no-store'}))" in f, "service worker: other /api/ calls still go to the network uncached")

# ---- same-network banner is under the header and not over a playing film (MS-110)
css = (ROOT / "app" / "static" / "style.css").read_text()
i = css.index(".samenet{"); rule = css[i:css.index("}", i)]
check("top:calc(var(--top-h" in rule and "bottom:" not in rule, "same-network banner sits under the header, not at the bottom")
check("body:has(#player:not(.hidden)) .samenet{display:none}" in css, "same-network banner is hidden while the player is open")

for sid in ("v2100-short", "v2100-full", "v2100-dead", "v2100-reset"):
    shutil.rmtree(transcode.config.TRANSCODE_DIR / sid, ignore_errors=True)

print("FAILED: %d" % failed if failed else "all passed")
sys.exit(1 if failed else 0)
