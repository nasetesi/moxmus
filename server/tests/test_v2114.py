"""2.11.4 (MS-113): turning on a burned-in caption track mid-film no longer waits half a minute.
The seek lead-in is dropped before the overlay chain, and a VAAPI burn-in starts at CPU decode + GPU encode."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MS_DATA_DIR", tempfile.mkdtemp(prefix="ms2114-"))
from app import db, hwaccel, transcode, version

db.migrate()
failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.11.4 burned-in captions start quickly")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 11, 4), "version is 2.11.4 or later (%s)" % version.__version__)

full = hwaccel.burn_filter_complex("full", "vaapi", 3840, 1610, 2,
                                   base_video_f="scale_vaapi=w=3840:h=1610:format=nv12", lead_s=20)
check(full.startswith("[0:v:0]trim=start=19.500,scale_vaapi="), "full: lead-in is dropped before scale and download")
enc = hwaccel.burn_filter_complex("enc", "vaapi", 3840, 1610, 2, lead_s=20)
check(enc.startswith("[0:v:0]trim=start=19.500,scale="), "enc: lead-in is dropped before the CPU scale")
cpu = hwaccel.burn_filter_complex("cpu", "cpu", 1920, 804, 2, lead_s=20)
check(cpu.startswith("[0:v:0]trim=start=19.500,"), "cpu: lead-in is dropped first as well")
none = hwaccel.burn_filter_complex("enc", "vaapi", 3840, 1610, 2)
check("trim=" not in none, "a start at the beginning has no trim")
check("trim=" not in hwaccel.burn_filter_complex("enc", "vaapi", 1920, 804, 2, lead_s=0.4), "a lead-in under half a second is left alone")
check(full.count("trim=") == 1 and "[0:2]format=yuva420p" in full, "the caption input is not trimmed (a line already on screen stays)")


def film(**kw):
    it = {"id": 9114, "path": "/nonexistent/film.mkv", "media_type": "video", "vcodec": "hevc", "width": 3840,
          "height": 1610, "duration": 15000.0, "bitrate": 20000000, "title": "Film", "audio_streams": "[]",
          "subtitle_streams": "[]"}
    it.update(kw)
    return it


real = hwaccel.active
try:
    hwaccel.active = lambda: ("vaapi", "/dev/dri/renderD128")
    s = transcode.Session("burn2114", film(), "1080p", 0, burn=2)
    check(s.stage == "enc" and "full" in s.stages, "a VAAPI burn-in starts at CPU decode + GPU encode (%s of %s)" % (s.stage, s.stages))
    cmd = s._cmd(623)
    fc = cmd[cmd.index("-filter_complex") + 1]
    check("trim=start=19.500," in fc and "hwdownload" not in fc, "a mid-film burn-in start trims the lead-in and has no download step")
    check("-ss" in cmd[cmd.index("-i"):], "the exact output seek is still there")
    fc0 = s._cmd(0)[s._cmd(0).index("-filter_complex") + 1]
    check("trim=" not in fc0, "a burn-in start at 0:00 has no trim")
    p = transcode.Session("plain2114", film(), "1080p", 0, burn=0)
    check(p.stage == "full", "without a burned-in track the stream still starts on the full GPU path (%s)" % p.stage)
    hwaccel.active = lambda: ("nvenc", "")
    n = transcode.Session("nv2114", film(), "1080p", 0, burn=2)
    check(n.stage == "enc" and "full" not in n.stages, "NVENC burn-in is unchanged (%s of %s)" % (n.stage, n.stages))
finally:
    hwaccel.active = real

print("FAILED %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
