"""2.8.3: mid-title transcodes start the first frame at exactly t0.

Input -ss alone snaps to the previous keyframe, often 8-10 s early on a 4K
film. A 20 s preroll plus an accurate output -ss lands on t0, and
-output_ts_offset still stamps the HLS timeline in title time. Remux is
unchanged: it still cuts only at probed keyframes.

    PYTHONPATH=<site> python3 tests/test_v283.py        (no network, no server, no ffmpeg)
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v283-")
(Path(os.environ["MS_DATA_DIR"])).mkdir(parents=True, exist_ok=True)

from app import db, transcode as tc, hwaccel  # noqa: E402
from app.version import __version__  # noqa: E402
db.migrate()
hwaccel.active = lambda: ("cpu", None)

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def opt(cmd, name):
    return [cmd[i + 1] for i, a in enumerate(cmd) if a == name and i + 1 < len(cmd)]


def ss_around(cmd):
    i = cmd.index("-i")
    before = [cmd[k + 1] for k, a in enumerate(cmd) if a == "-ss" and k < i]
    after = [cmd[k + 1] for k, a in enumerate(cmd) if a == "-ss" and k > i]
    return before, after


check(tuple(int(x) for x in __version__.split(".")) >= (2, 8, 3), "version is 2.8.3 or later (%s)" % __version__)
check(tc.SEEK_PREROLL == 20.0, "preroll is 20 s")

print("accurate_seek_args")
check(tc.accurate_seek_args(0) == ([], []), "t0=0 adds no -ss")
check(tc.accurate_seek_args(10) == ([], ["-ss", "10.000"]), "t0 under the preroll is output-seek only")
check(tc.accurate_seek_args(20) == ([], ["-ss", "20.000"]), "t0 equal to the preroll is output-seek only")
check(tc.accurate_seek_args(3774) == (["-ss", "3754.000"], ["-ss", "20.000"]),
      "t0 past the preroll is a hybrid input + output seek")

print("transcode command")

def film(**extra):
    it = {"id": 1, "path": "/tmp/f.mkv", "width": 1920, "height": 1080, "vcodec": "hevc",
          "media_type": "video", "duration": 6000, "bitrate": 8000000, "mtime": 1.0,
          "container": "matroska,webm", "pix_fmt": "yuv420p",
          "audio_streams": "[]", "subtitle_streams": "[]", "external_subs": "[]", "acodec": "aac"}
    it.update(extra)
    return it


def trans_cmd(start, profile="1080p"):
    s = tc.Session("t", film(), profile, 0, burn=0)
    s.stages = ["cpu"]
    s.stage_i = 0
    return s._cmd(start)


cmd0 = trans_cmd(0)
b, a = ss_around(cmd0)
check(b == [] and a == [], "a start at 0 has no -ss")
check(opt(cmd0, "-output_ts_offset") == ["0.000"], "start 0 keeps a 0 title-time offset")

cmd = trans_cmd(1887)
b, a = ss_around(cmd)
check(b == ["3754.000"] and a == ["20.000"], "start 1887: input 3754, output 20")
check(opt(cmd, "-output_ts_offset") == ["3774.000"], "title-time offset stays t0=3774, not the preroll")
check(cmd.index("-ss") < cmd.index("-i") < len(cmd) - 1 - list(reversed(cmd)).index("-ss"),
      "input -ss is before -i and output -ss is after")

cmd5 = trans_cmd(5)
b, a = ss_around(cmd5)
check(b == [] and a == ["10.000"] and opt(cmd5, "-output_ts_offset") == ["10.000"],
      "a 10 s start is an accurate output seek with title-time offset 10")

print("remux still cuts only at probed keyframes (one input -ss, no accurate output -ss)")
it = film(vcodec="h264")
s = tc.Session("r", it, "direct", 0)  # may not be remux
# Build remux cmd directly if the session exposes it.
if hasattr(s, "_remux_cmd"):
    s.bounds = [0.0, 4.2, 9.0, 13.5, 20.0, 31.0, 36.5, 44.0]
    s.hevc = False
    s.dir = Path(tempfile.mkdtemp(prefix="ms-v283-rx-"))
    s.audio_idx = 0
    rcmd = s._remux_cmd(3)
    rb, ra = ss_around(rcmd)
    check(rb == ["13.700"] and ra == [], "remux seeks 0.2 s past the keyframe, and only before -i")
    check(opt(rcmd, "-output_ts_offset") == ["13.700"], "remux ts offset matches the keyframe seek")
else:
    check(False, "_remux_cmd is present")

# source guard: remux function must not call accurate_seek_args
src = (ROOT / "app" / "transcode.py").read_text()
remux = src.split("def _remux_cmd", 1)[1].split("def ", 1)[0]
check("accurate_seek_args" not in remux, "_remux_cmd does not use the transcode hybrid seek")

print("FAILED: %s" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
