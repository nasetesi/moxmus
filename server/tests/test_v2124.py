"""2.12.4 (MS-120): the GPU does the work. Slow is not failed, no fallback onto a busy CPU, a step-down starts on the
GPU again, one 4K GPU start at a time, a smaller VAAPI surface pool on small-VRAM AMD cards, and a transcode limit that
counts GPU cost and answers a new viewer with "Server busy, try again shortly" (HTTP 503) instead of stopping someone.

Background: on the AMD Vega 8 test server two 4K seeks that started together both missed the 20 s "no output" deadline,
were moved onto CPU decode for good (410-610 % CPU), and a phone's later 480p step inherited that and fell to libx264.

    python3 tests/test_v2124.py
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2124-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_MAX_TRANSCODES", None)
os.environ.pop("MS_VAAPI_EXTRA_FRAMES", None)
from app import db, hwaccel, settings, transcode  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def section(t):
    print("\n" + t, flush=True)


db.migrate()
VID = Path(TMP) / "film.mkv"
VID.write_bytes(b"\0" * 1024)
BASE = {"media_type": "video", "vcodec": "hevc", "pix_fmt": "yuv420p", "hdr_type": "sdr", "duration": 7200,
        "bitrate": 7000000, "audio_streams": "[]", "path": str(VID), "title": "Test film"}
UHD = dict(BASE, width=3840, height=2160)
SCOPE = dict(BASE, width=3840, height=1600)       # Blacklight-style scope 4K
HD = dict(BASE, width=1920, height=1080)

REAL = {k: getattr(transcode, k) for k in ("cpu_load", "FOURK_GATE_S")}
REAL_ACTIVE = hwaccel.active
REAL_START = transcode.Session.start


def gpu(on=True):
    hwaccel.active = (lambda: ("vaapi", "/dev/dri/renderD128")) if on else (lambda: (None, None))


def reset():
    for s in list(transcode._sessions.values()):
        s.destroyed = True
    transcode._sessions.clear()
    transcode._sticky.clear()
    transcode._slow.clear()
    transcode.clear_restart_guard()
    transcode.cpu_load = lambda: 0.1
    settings.put("max_transcodes", "8")


starts = []


def fake_start(self, seg, seek=False):
    """Record the start instead of running ffmpeg (keeps the 2.12.4 bits of start(): _soft_back, timestamps)."""
    if getattr(self, "_soft_back", None) is not None:
        self.stage_i = self._soft_back
        self._soft_back = None
    self.start_seg = seg
    self.started_at = time.time()
    self._slow_hold = 0
    self._slow_n = None
    starts.append((self.sid, self.stage))


transcode.Session.start = fake_start
gpu(True)

# ------------------------------------------------------------------ version
section("version")
check(tuple(int(x) for x in __version__.split(".")) >= tuple(int(x) for x in "2.12.4".split(".")), "version is 2.12.4 or later (%s)" % __version__)

# ------------------------------------------------------------------ ask 7: limit by cost, server busy
section("ask 7: the limit counts GPU cost; at the limit the new viewer gets 'server busy'")
reset()
check(not issubclass(transcode.ServerBusy, ValueError), "ServerBusy is not a ValueError (the playlist route swallows those)")
check(str(transcode.ServerBusy()) == "Server busy, try again shortly", "the busy message is the friendly one")
check(transcode.stream_cost(UHD, "1080p") == 1.0 and transcode.stream_cost(SCOPE, "1440p.hevc") == 1.0,
      "a 4K-source transcode costs 1 (3840x1600 scope counts as 4K)")
check(transcode.stream_cost(HD, "720p") == 0.5, "a 1080p-source transcode costs 1/2")
check(transcode.stream_cost(UHD, "remux") == 0 and transcode.stream_cost(UHD, "audio") == 0, "remux and audio cost nothing")
check(transcode.stream_cost(HD, "720p", hw_on=False) == 1.0, "without a GPU every transcode costs 1")
settings.put("max_transcodes", "2")
a = transcode.get_session(dict(UHD, id=11), "1440p", 0, 1, "tvA")
b = transcode.get_session(dict(SCOPE, id=12), "1080p", 0, 1, "ipadB")
busy = None
try:
    transcode.get_session(dict(UHD, id=13), "1080p", 0, 2, "phoneC")
except transcode.ServerBusy as e:
    busy = e
check(busy is not None, "a third 4K transcode at limit 2 is refused with ServerBusy")
check(a.sid in transcode._sessions and b.sid in transcode._sessions and not getattr(a, "destroyed", False) and not getattr(b, "destroyed", False),
      "nobody already watching is stopped (2.12.3 evicted the least recently used viewer)")
check(len(transcode._sessions) == 2, "the refused viewer gets no session (no step-down either)")
# a quality step on a device that already streams frees its own slot first: never refused for itself
a2 = transcode.get_session(dict(UHD, id=11), "480p", 0, 1, "tvA")
check(a2.sid in transcode._sessions and getattr(a, "destroyed", False), "a step-down on the same device at the limit is allowed (replaces its own stream)")
reset()
settings.put("max_transcodes", "2")
transcode.get_session(dict(UHD, id=21), "1440p", 0, 1, "p1")
transcode.get_session(dict(HD, id=22), "720p", 0, 1, "p2")
ok = True
try:
    transcode.get_session(dict(HD, id=23), "720p", 0, 1, "p3")
except transcode.ServerBusy:
    ok = False
check(ok and abs(transcode.gpu_load() - 2.0) < 1e-6, "4K + two 1080p fit limit 2 (1 + 1/2 + 1/2)")
# stale sessions (past IDLE_KILL_S) do not hold the limit
for s in transcode._sessions.values():
    s.last_access = time.time() - transcode.IDLE_KILL_S - 5
ok = True
try:
    transcode.get_session(dict(UHD, id=24), "1080p", 0, 3, "p4")
except transcode.ServerBusy:
    ok = False
check(ok and len(transcode._sessions) == 1, "sessions already past the idle timeout are cleaned up instead of blocking a newcomer")
src = (ROOT / "app/transcode.py").read_text()
check('destroy("cap")' not in src and src.count("raise ServerBusy()") == 1,
      "one at-cap code path (admit), and it never evicts")

section("ask 7: suggested limit from the detected card")
sysfs = Path(TMP) / "sys"
dev = sysfs / "class/drm/renderD128/device"
dev.mkdir(parents=True)
os.environ["MS_HW_SYSFS"] = str(sysfs)


def card(vendor, vram):
    (dev / "vendor").write_text(vendor + "\n")
    (dev / "mem_info_vram_total").write_text(str(vram) + "\n")
    (dev / "mem_info_vram_used").write_text(str(int(vram * 0.5)) + "\n")


card("0x1002", 3 * 1073741824)
settings.put("max_transcodes", "")
sug, why = transcode.suggested_max_transcodes()
check(sug == 2 and "3 GB" in why, "AMD with a 3 GB carve-out: suggested limit 2 (%s, %s)" % (sug, why))
check(transcode.max_transcodes() == 2, "with the box left empty the suggestion is the limit")
settings.put("max_transcodes", "3")
check(transcode.max_transcodes() == 3, "a number set in Settings wins over the suggestion")
settings.put("max_transcodes", "")
os.environ["MS_MAX_TRANSCODES"] = "5"
check(transcode.max_transcodes() == transcode.config.MAX_TRANSCODES, "MS_MAX_TRANSCODES still wins over the suggestion")
os.environ.pop("MS_MAX_TRANSCODES")
card("0x1002", 16 * 1073741824)
check(transcode.suggested_max_transcodes()[0] == 4, "a 16 GB AMD card keeps the old default 4")
card("0x8086", 0)
check(transcode.suggested_max_transcodes()[0] == 4, "Intel keeps the old default 4")
gpu(False)
check(transcode.suggested_max_transcodes()[0] == transcode.config.MAX_TRANSCODES, "no GPU keeps the old default")
gpu(True)

section("ask 5: VAAPI surface pool")
card("0x1002", 3 * 1073741824)
check(hwaccel.small_vram("/dev/dri/renderD128") and hwaccel.extra_frames("/dev/dri/renderD128") == 24,
      "small-VRAM AMD card: extra_hw_frames 24")
pre, vf, enc = hwaccel.stage_args("vaapi", "/dev/dri/renderD128", "full", 1080, 8000, variant={"low_power": False, "profile": "high"})
check(pre[pre.index("-extra_hw_frames") + 1] == "24", "the full stage asks for 24 extra frames (%s)" % pre)
pre, vf, enc = hwaccel.stage_args("vaapi", "/dev/dri/renderD128", "enc", 1080, 8000, variant={"low_power": False, "profile": "high"})
check("hwupload=extra_hw_frames=24" in vf, "the enc stage uploads with 24 extra frames")
check(abs(hwaccel.vram_used_pct("/dev/dri/renderD128") - 50.0) < 0.2, "VRAM use is read from amdgpu sysfs")
card("0x1002", 16 * 1073741824)
check(hwaccel.extra_frames("/dev/dri/renderD128") == 64, "big AMD card keeps 64")
card("0x8086", 0)
check(hwaccel.extra_frames("/dev/dri/renderD128") == 64, "Intel (Arc) keeps 64")
card("0x1002", 3 * 1073741824)
gsrc = (ROOT / "app/hwaccel.py").read_text() + (ROOT / "app/hdr.py").read_text()
vaapi_part = gsrc.split("def stage_args(")[1].split('if method == "qsv":')[0]
check('"64"' not in vaapi_part and "extra_hw_frames=64" not in (ROOT / "app/hdr.py").read_text(),
      "no VAAPI path hard-codes 64 any more (full, enc, HDR tone-map)")
env_ex = (ROOT / ".env.example").read_text()
check("\nMS_MAX_TRANSCODES=" not in env_ex and "# MS_MAX_TRANSCODES" in env_ex,
      ".env.example leaves MS_MAX_TRANSCODES unset so new installs use the suggestion")
card("0x8086", 0)
os.environ["MS_VAAPI_EXTRA_FRAMES"] = "16"
check(hwaccel.extra_frames("/dev/dri/renderD128") == 16, "MS_VAAPI_EXTRA_FRAMES overrides")
os.environ["MS_VAAPI_EXTRA_FRAMES"] = "500"
check(hwaccel.extra_frames("/dev/dri/renderD128") == 64, "an out-of-range override is ignored")
os.environ.pop("MS_VAAPI_EXTRA_FRAMES")
card("0x1002", 3 * 1073741824)

# ------------------------------------------------------------------ ask 1: slow is not failed
section("ask 1: slow is not failed")
reset()
s = transcode.get_session(dict(SCOPE, id=31), "1080p", 0, 1, "web1")
check(s.stages == ["full", "enc", "cpu"] and s.stage == "full", "a 4K SDR stream starts on full")
check(s.stall_limit() == 45, "a 4K-source start gets 45 s before it counts as slow")
h = transcode.get_session(dict(HD, id=32), "720p", 0, 2, "web2")
check(h.stall_limit() == 20, "a lone 1080p-source start keeps 20 s")


class Alive:
    def poll(self):
        return None


s.proc = Alive()
check(h.stall_limit() == 45, "...but gets 45 s while another GPU session runs")
s.proc = None
moved = s._slow_start(100)
check(moved and s.stage == "enc", "a slow full start with an idle CPU moves to CPU decode for this run")
check(s.sid not in transcode._sticky, "...and it is NOT sticky (first slow start)")
check(s._soft_back == 0, "...and the stream's next start tries full again")
s.start(200, seek=True)
check(s.stage == "full", "a seek after a one-off slow start runs on full again")
moved = s._slow_start(200)
check(moved and s.sid in transcode._sticky and transcode._sticky[s.sid]["hard"] is False,
      "the next full start slow as well: now sticky (marked as a slow-start sticky, not a hard failure)")
reset()
s = transcode.get_session(dict(SCOPE, id=33), "1080p", 0, 1, "web3")
transcode.note_slow(s.sid, "full")
transcode.clear_slow(s.sid, "full")
check(s._slow_start(10) and s.sid not in transcode._sticky, "output on full in between resets the count")

# ------------------------------------------------------------------ ask 2: no fallback onto a busy CPU
section("ask 2: never fall back onto a busy CPU")
reset()
transcode.cpu_load = lambda: 0.8
s = transcode.get_session(dict(SCOPE, id=41), "1080p", 0, 1, "web4")
s.started_at = time.time() - 60
moved = s._slow_start(5)
check(not moved and s.stage == "full" and not s.failed, "slow full start + busy CPU: stays on full (ffmpeg keeps going)")
check(s._slow_hold == s.started_at, "...and the decision is made once per run")
s._fallback(5, "ffmpeg exited rc=1: boom", hard=True)
check(s.failed == transcode.BUSY_MESSAGE and s.busy and s.stage == "full",
      "a hard GPU error with a busy CPU ends with 'server busy', not a CPU decode")
transcode.cpu_load = lambda: 0.1
reset()
other = transcode.get_session(dict(UHD, id=42), "1080p", 0, 1, "web5")
other.stage_i = 1
other.proc = Alive()
check(transcode.cpu_busy(), "another stream decoding a 4K source on the CPU counts as a busy CPU")
s = transcode.get_session(dict(SCOPE, id=43), "1080p", 0, 2, "web6")
check(not s._slow_start(5) and s.stage == "full", "...so a second slow 4K start stays on the GPU")
other.proc = None
s2 = transcode.get_session(dict(SCOPE, id=44), "480p", 0, 3, "web7")
s2.stage_i = 1
check(not s2._slow_start(5) and s2.stage == "enc", "a slow enc run of a 4K source never drops to libx264")
reset()
s = transcode.get_session(dict(SCOPE, id=45), "1080p", 0, 1, "web8")
s._fallback(5, "ffmpeg exited rc=1: real error", hard=True)
check(s.stage == "enc" and transcode._sticky[s.sid]["hard"] is True, "a real ffmpeg error with an idle CPU still falls back (sticky, as before)")

# ------------------------------------------------------------------ ask 3: profile change resets the stage
section("ask 3: a step-down starts on the GPU again")
reset()
big = transcode.get_session(dict(SCOPE, id=51), "1440p.hevc", 0, 1, "phone")
low_sid = transcode.session_id(51, "480p", 0, 1, "phone")
transcode.remember_stage(low_sid, "enc", "no output after 45s", failed="full", hard=False)
low = transcode.get_session(dict(SCOPE, id=51), "480p", 0, 1, "phone")
check(low.sid == low_sid and low.stage == "full", "the phone's 480p step (same sid as an earlier slow 480p run) starts on full")
check(low_sid not in transcode._sticky, "...and the slow-start sticky is dropped")
reset()
low_sid = transcode.session_id(52, "480p", 0, 1, "phone")
transcode.remember_stage(low_sid, "enc", "ffmpeg exited rc=1", failed="full", hard=True)
transcode.get_session(dict(SCOPE, id=52), "1080p", 0, 1, "phone")
low = transcode.get_session(dict(SCOPE, id=52), "480p", 0, 1, "phone")
check(low.stage == "enc", "a hard ffmpeg failure on full is still remembered across a step")
reset()
low_sid = transcode.session_id(53, "480p", 0, 1, "phone")
transcode.remember_stage(low_sid, "cpu", "no output after 20s", failed="enc", hard=True)
low = transcode.get_session(dict(SCOPE, id=53), "480p", 0, 1, "phone")
check(low.stage == "full", "a <=480p output from a 4K source never starts on libx264 while full has not failed")

# ------------------------------------------------------------------ ask 4: one 4K GPU start at a time
section("ask 4: 4K GPU starts take turns")
reset()
transcode.FOURK_GATE_S = 0.6
x = transcode.get_session(dict(UHD, id=61), "1080p", 0, 1, "g1")
y = transcode.get_session(dict(UHD, id=62), "1080p", 0, 2, "g2")
transcode._gate.update(sid=None, at=0)
check(transcode.wait_4k_turn(x) < 0.05, "the first 4K start goes at once")
x.proc = Alive()
waited = transcode.wait_4k_turn(y)
check(0.5 <= waited <= 1.0, "a second 4K start waits while the first has no segment (%.2fs, capped)" % waited)
transcode._gate.update(sid=x.sid, at=time.time())
x._out_seen = True
check(transcode.wait_4k_turn(y) < 0.05, "...and goes at once when the first already has output")
x.proc = None
transcode.FOURK_GATE_S = REAL["FOURK_GATE_S"]
check("wait_4k_turn(self)" in src, "Session.start() calls the gate for 4K full starts")

# ------------------------------------------------------------------ ask 6: bottleneck
section("ask 6: what limits transcoding")
reset()
settings.put("max_transcodes", "1")
transcode.get_session(dict(UHD, id=71), "1080p", 0, 1, "b1")
check(transcode.bottleneck() == "gpu", "limit full -> GPU-bound")
reset()
transcode.cpu_load = lambda: 0.9
check(transcode.bottleneck() == "cpu", "high load -> CPU-bound")
transcode.cpu_load = lambda: 0.1
(dev / "mem_info_vram_used").write_text(str(int(3 * 1073741824 * 0.95)))
check(transcode.bottleneck() == "gpu", "VRAM 95 % -> GPU-bound")
(dev / "mem_info_vram_used").write_text(str(int(3 * 1073741824 * 0.2)))
from app import sysstat  # noqa: E402
snap = sysstat._sample()
check("limit" in snap["hw"] and "bound" in snap["hw"], "Server status reports the limit use and the bottleneck")

# ------------------------------------------------------------------ peers
section("shared-server streams")
reset()
settings.put("max_transcodes", "3")
transcode.get_session(dict(UHD, id=81), "1080p", 0, 1, "l1")
check(not transcode.peers_blocked(), "one 4K stream of 3: a peer may start")
transcode.get_session(dict(UHD, id=82), "1080p", 0, 2, "l2")
check(transcode.peers_blocked(), "two 4K streams of 3: the last unit stays for local viewers")
fsrc = (ROOT / "app/fed.py").read_text()
check("except transcode.ServerBusy" in fsrc, "a peer's stream at the limit gets the federation 'busy' answer")

# ------------------------------------------------------------------ HTTP
section("HTTP: 503 + X-MOXMUS-Busy")
reset()
from fastapi import HTTPException  # noqa: E402
from app import server  # noqa: E402
e = server._server_busy()
check(e.status_code == 503 and e.detail == "Server busy, try again shortly" and e.headers.get("X-MOXMUS-Busy") == "1"
      and e.headers.get("Retry-After") == "30", "the busy answer is 503 with Retry-After and X-MOXMUS-Busy")
real_get_item, real_stuck, real_gs = server._get_item, server._refuse_if_share_stuck, transcode.get_session
server._get_item = lambda i: dict(UHD, id=i)
server._refuse_if_share_stuck = lambda it: None


def raise_busy(*a, **k):
    raise transcode.ServerBusy()


transcode.get_session = raise_busy


class Req:
    url = type("U", (), {"path": "/api/items/5/hls/1080p/index.m3u8", "query": ""})()
    headers = {}
    query_params = {}
    cookies = {}


status = None
try:
    server.hls_playlist(5, "1080p", Req(), u={"id": 1, "username": "t"}, nocap=1)
except HTTPException as ex:
    status = (ex.status_code, (ex.headers or {}).get("X-MOXMUS-Busy"))
except Exception as ex:   # noqa: BLE001
    status = ("error", repr(ex)[:200])
check(status == (503, "1"), "the playlist route answers a full server with 503 busy (%s)" % (status,))
status = None
try:
    server._hls_session(5, "1080p", 0, {"id": 1}, "p", nocap=1)
except HTTPException as ex:
    status = ex.status_code
check(status == 503, "segment / init requests answer 503 busy too")
server._get_item, server._refuse_if_share_stuck, transcode.get_session = real_get_item, real_stuck, real_gs

# ------------------------------------------------------------------ web player
section("web player and Settings")
js = (ROOT / "app/static/app.js").read_text()
check('SERVER_BUSY_MSG = "Server busy, try again shortly"' in js, "the player has the friendly message")
i_busy = js.find("if (hlsBusy(data)) { showServerBusy(); return; }")
i_down = js.find("hiresDown(d)")
check(0 < i_busy < i_down, "busy is checked before the 2K/4K step-down and the network retry")
check('getResponseHeader("X-MOXMUS-Busy")' in js and 'r.headers.get("X-MOXMUS-Busy")' in js,
      "hls.js and Safari's native player both recognise the busy answer")
check("Press play to try again" in js, "the viewer is told how to retry")
check("hwLimitHelp(st)" in js and "a 4K movie counts as 1" in js and "nobody already watching is stopped" in js,
      "Settings explains what the limit counts and what happens at it")
check('"Transcode limit"' in js and "GPU-bound" in js and "CPU-bound" in js, "Server status shows the limit use and GPU/CPU-bound")
import shutil, subprocess  # noqa: E402,E401
node = shutil.which("node")
if node:
    r = subprocess.run([node, "--check", str(ROOT / "app/static/app.js")], capture_output=True, text=True)
    check(r.returncode == 0, "app.js parses (%s)" % r.stderr[:200])
else:
    print("  skip - node not installed")

transcode.Session.start = REAL_START
hwaccel.active = REAL_ACTIVE
transcode.cpu_load = REAL["cpu_load"]
os.environ.pop("MS_HW_SYSFS", None)
reset()
print("\n%d failed" % len(fails))
if fails:
    for f in fails:
        print("FAILED: " + f)
    sys.exit(1)
print("ALL OK")
