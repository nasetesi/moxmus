"""2.8.0: resuming an H.264 remux (keyframe-cut MPEG-TS) lands where the viewer was.

Clients send start=floor(position / SEG). The remux playlist is indexed by probed keyframe cuts (3 s or more
apart), so that number used to be read as a cut index and a resume at 7:00 started far past 7:00 (and a quality
switch from Direct to Remux did the same). The server now maps the time to the cut that holds it.

    PYTHONPATH=<site> python3 tests/test_v280.py        (no network, no server, no ffmpeg)
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v280-")
from app import transcode as tc  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 8, 0), "version is 2.8.0 or later (%s)" % __version__)

bounds = [0.0, 4.2, 9.0, 13.5, 20.0, 31.0, 36.5, 44.0]
print("bounds_index")
check(tc.bounds_index(bounds, 0) == 0, "0 s -> first cut")
check(tc.bounds_index(bounds, 4.2) == 1, "exactly on a cut -> that cut")
check(tc.bounds_index(bounds, 12.9) == 2, "between cuts -> the cut before")
check(tc.bounds_index(bounds, 40) == 6, "late -> 36.5 s cut")
check(tc.bounds_index(bounds, 9999) == 7, "past the end -> last cut")
check(tc.bounds_index(None, 30) == 0 and tc.bounds_index([], 30) == 0, "no bounds -> 0")

print("client start= (SEG units) -> cut index")
for pos in (31.0, 36.0, 40.0):
    client_start = int(pos // tc.SEG)
    idx = tc.bounds_index(bounds, client_start * tc.SEG)
    check(bounds[idx] <= pos and (idx == len(bounds) - 1 or bounds[idx + 1] > client_start * tc.SEG),
          "position %.0fs: start=%d resumes at cut %d (%.1fs), not at index %d" % (pos, client_start, idx, bounds[idx], client_start))
old_idx = min(int(40.0 // tc.SEG), len(bounds) - 1)
check(old_idx == 7 and tc.bounds_index(bounds, 20 * tc.SEG) == 6, "the old reading of start=20 (index 7 = 44 s) is gone (now 36.5 s)")

print("playlist lists from the mapped cut")
item = {"duration": 50.0}
pl = tc.playlist(item, "", bounds, None, start=tc.bounds_index(bounds, 20 * tc.SEG))
check("#EXT-X-MEDIA-SEQUENCE:6" in pl and "seg6.ts" in pl and "seg5.ts" not in pl, "media sequence 6, seg5 not listed")
sec = sum(float(l.split(":")[1].rstrip(",")) for l in pl.splitlines() if l.startswith("#EXTINF"))
check(abs(sec - (50.0 - bounds[6])) < 0.01, "listed duration %.2f s = item duration minus cut start (client calibrates its base from this)" % sec)

print("wired into hls_playlist")
src = (ROOT / "app" / "server.py").read_text()
check("transcode.bounds_index(bounds, play_start * transcode.SEG)" in src, "hls_playlist maps start through bounds_index when bounded")

print("FAILED: %s" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
