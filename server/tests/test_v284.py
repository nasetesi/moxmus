"""2.8.4: mid-title HEVC remux does not IndexError, and burn=0 has no subtitle filter.

On 2026-11-29 the phone (player 2.9.3) asked for a mid-title remux of The Return
of the King (HEVC). hls_playlist cleared `bounds` so the fMP4 playlist was
correct, but then passed the raw SEG-sized start= (e.g. 2396) into _remux_cmd,
which did `b[start]` and raised IndexError. 2.8.4 maps that start through the
keyframe list and clamps. burn=0 transcodes must use -sn and must not overlay
PGS; burn=N must include the overlay for stream N.

    PYTHONPATH=<site> python3 tests/test_v284.py        (no network, no live GPU, no ffmpeg encode)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v284-")
Path(os.environ["MS_DATA_DIR"]).mkdir(parents=True, exist_ok=True)

from app import db, transcode as tc, hwaccel  # noqa: E402
from app.version import __version__  # noqa: E402
db.migrate()
hwaccel.active = lambda: ("cpu", None)

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def film(**extra):
    it = {"id": 1001, "path": "/tmp/sample.mkv", "width": 3840, "height": 1610, "vcodec": "hevc",
          "media_type": "video", "duration": 15797.743, "bitrate": 6671794, "mtime": 1.0,
          "container": "matroska,webm", "pix_fmt": "yuv420p",
          "audio_streams": json.dumps([{"index": 1, "codec": "aac", "channels": 6}]),
          "subtitle_streams": json.dumps([
              {"index": 2, "codec": "hdmv_pgs_subtitle", "lang": "eng", "title": "SDH", "text": False}
          ]),
          "external_subs": "[]", "acodec": "aac"}
    it.update(extra)
    return it


check(tuple(int(x) for x in __version__.split(".")) >= (2, 8, 4), "version is 2.8.4 or later (%s)" % __version__)

print("HEVC remux mid-title start is mapped to a keyframe, not used as a raw index")
# Keyframes every 4 s for 8000 s → 2000 entries. A SEG-sized start of 2396
# (the value that crashed on 2026-11-29) is past the end of this list.
cuts = [float(i * 4) for i in range(2000)]
s = tc.Session("r", film(), "remux", 0)
s.bounds = cuts
s.hevc = True
s.dir = Path(tempfile.mkdtemp(prefix="ms-v284-rx-"))
s.audio_idx = 0
try:
    rcmd = s._remux_cmd(2396)
    crashed = False
except IndexError:
    rcmd, crashed = [], True
check(not crashed, "_remux_cmd(2396) does not raise IndexError")
if not crashed:
    # 2396 * 2s = 4792 s → bounds_index = 1198, seek = 1198*4 + 0.2 = 4792.2
    ss = [rcmd[i + 1] for i, a in enumerate(rcmd) if a == "-ss"]
    check(ss == ["4792.200"], "mapped start 2396 lands at keyframe 4792.2 s (got %s)" % ss)
    check("-sn" in rcmd, "remux still strips subtitles (-sn)")
    check(not any("overlay" in a or "subtitles=" in a for a in rcmd), "remux has no subtitle filter")

print("in-range remux start is unchanged")
s2 = tc.Session("r2", film(vcodec="h264"), "remux", 0)
s2.bounds = [0.0, 4.2, 9.0, 13.5, 20.0]
s2.hevc = False
s2.dir = Path(tempfile.mkdtemp(prefix="ms-v284-rx2-"))
s2.audio_idx = 0
rcmd2 = s2._remux_cmd(3)
ss2 = [rcmd2[i + 1] for i, a in enumerate(rcmd2) if a == "-ss"]
check(ss2 == ["13.700"], "in-range remux start 3 is still 13.5+0.2 (got %s)" % ss2)

print("transcode burn=0 has no subtitle overlay; burn=2 does")

def trans(burn, profile="1080p"):
    sess = tc.Session("t%d" % burn, film(), profile, 0, burn=burn)
    sess.stages = ["cpu"]
    sess.stage_i = 0
    sess.dir = Path(tempfile.mkdtemp(prefix="ms-v284-t-"))
    return sess._cmd(100)  # mid-title, 200 s

off = trans(0)
check("-sn" in off, "Off / burn=0 uses -sn")
join = " ".join(off)
check("overlay" not in join and "subtitles=" not in join and "[sub]" not in join,
      "Off / burn=0 ffmpeg args have no subtitles filter")
check("0:2" not in join and "0:s:0" not in join, "Off / burn=0 does not map the PGS stream")

on = trans(2)
join_on = " ".join(on)
check("-sn" not in on or "filter_complex" in on, "burn=2 does not simply strip subs")
check("overlay" in join_on or "[sub]" in join_on or "0:2" in join_on,
      "burn=2 ffmpeg args include the PGS overlay (got filter or map)")

# Same for a 2K / 4K profile name if the session accepts it
for profile in ("720p", "1080p"):
    cmd = trans(0, profile)
    j = " ".join(cmd)
    check("-sn" in cmd and "overlay" not in j, "%s burn=0 has -sn and no overlay" % profile)

print("hls_playlist source maps remux_cuts even when playlist bounds is cleared")
src = (ROOT / "app" / "server.py").read_text()
check("remux_cuts" in src, "hls_playlist keeps remux_cuts for start mapping")
check("bounds_index(remux_cuts" in src, "HEVC remux start goes through bounds_index")

print("FAILED: %s" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
