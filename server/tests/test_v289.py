"""2.8.9: seeks do not trip the restart rate limit, and the GPU stall watchdog does not fire while
restarts are rate-limited (it used to drop full GPU -> CPU in one step)."""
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


print("2.8.9 restart guard and seeks")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 9), "version is 2.8.9 or later (%s)" % version.__version__)

item = {"id": 4242, "title": "The Isolate Thief", "path": "/tmp/ms-v289-missing.mkv",
        "duration": 7200, "width": 3840, "height": 2160, "vcodec": "", "media_type": "video"}


def sess(sid):
    transcode.clear_restart_guard(sid)
    return transcode.Session(sid, item, "1080p", 0)


# ---- what happened on 2026-12-01: starts at 2432, 2878 and 0 inside a minute, then Resume at 2314
s = sess("v289-seek")
for seg in (2432, 2878, 0):
    s.start_seg = seg
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is False, "three starts at three different places (seek, seek, reopen) are not rate-limited")
check(len(s._empty_starts) == 1, "each seek begins a new count (%d)" % len(s._empty_starts))
check(transcode.is_runaway(s) is False, "a session that was only seeked is not a runaway")
s.start_seg = 2314
transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is False, "the Resume start that followed is allowed at once")

# ---- a real loop is still caught
s = sess("v289-loop")
s.start_seg = 2314
for _ in range(transcode.EMPTY_RESTART_MAX):
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is True, "three starts on the same spot are still rate-limited")
s = sess("v289-near")
for seg in (100, 102, 99):
    s.start_seg = seg
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is True, "starts a few segments apart count as the same spot")
n = transcode.EMPTY_RESTART_SAME_SEGS
s = sess("v289-edge")
for seg in (100, 100 + n, 100):
    s.start_seg = seg
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is True, "exactly %d segments apart is still the same spot" % n)
s = sess("v289-edge2")
for seg in (100, 100 + n + 1, 100):
    s.start_seg = seg
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is False, "%d segments apart is a seek" % (n + 1))

# ---- the count survives destroy / recreate for the same spot, as in 2.6.5 (close and reopen loop)
a = sess("v289-reopen")
a.start_seg = 500
transcode.note_empty_start(a)
transcode.note_empty_start(a)
b = transcode.Session("v289-reopen", item, "1080p", 0)
b.start_seg = 500
transcode.note_empty_start(b)
check(transcode.restart_blocked(b) is True, "close and reopen on the same spot three times is still rate-limited")
transcode.clear_restart_guard("v289-reopen")
check("v289-reopen" not in transcode._sid_empty_seg, "clear_restart_guard(sid) forgets the last position")
transcode.note_empty_start(a)
transcode.clear_restart_guard()
check(not transcode._sid_empty_seg, "clear_restart_guard() forgets every position")

# ---- old starts still age out
s = sess("v289-age")
s.start_seg = 10
t0 = time.time()
transcode.note_empty_start(s, now=t0 - 200)
transcode.note_empty_start(s, now=t0 - 190)
transcode.note_empty_start(s, now=t0)
check(transcode.restart_blocked(s) is False, "starts older than the window do not count")

print("2.8.9 GPU stall watchdog while restarts are rate-limited")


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


def stalled(sid, blocked):
    s = sess(sid)
    s.hw = ("vaapi", "/dev/dri/renderD128")
    s.stages = ["full", "enc", "cpu"]
    s.stage_i = 0
    s.proc = _Proc()
    s.start_seg = 0
    s.started_at = time.time() - s.stall_limit() - 5      # 2.12.4: stall_limit() (20 s, or 45 s for 4K / a busy GPU)
    s.paused = False
    calls = []
    def fb(n, reason, hard=True):   # like the real one: move to the next stage, so the wait loop can end
        calls.append((n, reason))
        s.stage_i = len(s.stages) - 1
    s._fallback = fb
    s._resume_if_needed = lambda: None
    s.start = lambda n: None
    if blocked:
        s._backoff_until = time.time() + 30
    return s, calls


s, calls = stalled("v289-wd-blocked", True)
check(s.stage == "full" and s.running(), "test session: full GPU stage, ffmpeg running, no output for longer than HW_STALL_S")
r = s.get_segment(3, timeout=0.6)
check(r is None, "no segment comes back")
check(calls == [], "rate-limited: the watchdog does not blame the GPU (%d fallbacks)" % len(calls))
check(s.stage == "full", "the stream stays on the full GPU stage")

s, calls = stalled("v289-wd-free", False)
_real_load = transcode.cpu_load
transcode.cpu_load = lambda: 0.0      # 2.12.4: a slow run only moves when the CPU is free
s.get_segment(3, timeout=0.6)
transcode.cpu_load = _real_load
check(len(calls) >= 1 and calls[0][1].startswith("no output after "),
      "not rate-limited: a stalled GPU run still falls back as before")

src = (ROOT / "app/transcode.py").read_text()
check(src.count("and not restart_blocked(self)") >= 2, "the guard is checked before and inside the lock")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
