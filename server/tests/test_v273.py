"""2.7.3 in-process checks: what a sharing server offers a peer (qualities, 2K/4K, original), the grant ceiling,
the rate check that used to quietly turn 4K into 1440p, and the transcode bitrate cap near the source's own rate.

    PYTHONPATH=<site> python3 tests/test_v273.py        (no network, no server, no ffmpeg)
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v273-")
from fastapi import HTTPException  # noqa: E402
from app import fed, hwaccel, transcode as tc  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 3), "version is 2.7.3 or later (%s)" % __version__)

film = {"id": 1, "media_type": "video", "kind": "movie", "container": "mov,mp4,m4a,3gp,3g2,mj2", "vcodec": "h264", "pix_fmt": "yuv420p",
        "duration": 6000, "width": 1920, "height": 1080, "bitrate": 2060735}
uhd = dict(film, id=2, vcodec="hevc", width=3840, height=2160, bitrate=18_000_000)
G = lambda **k: dict({"max_quality": "1080p", "allow_transcode": 1, "max_mbps": 20}, **k)

print("source-sized bitrate cap")
check(tc.source_cap_kbps(film, "1080p") == 3090, "2 Mbit/s 1080p film: ceiling %s kbit/s (2.7.2 went to ~4950)" % tc.source_cap_kbps(film, "1080p"))
check(tc.source_cap_kbps(dict(film, bitrate=500_000), "1080p") == 3000, "a tiny source keeps the floor")
check(tc.source_cap_kbps(dict(uhd, bitrate=6_000_000), "720p") == 10800, "an H.265 source gets 1.8x as H.264")
check(tc.source_cap_kbps({"vcodec": "h264"}, "1080p") is None and tc.source_cap_kbps(uhd, "2160p") is None,
      "no source rate, or a 2K/4K profile: no extra cap")

print("the grant and the rate limit")
real = hwaccel.active
hwaccel.active = lambda: (True, "/dev/dri/renderD128")
check(fed._cap_profile(G(max_quality="original"), "2160p.hevc", uhd) == "2160p.hevc", "4K HEVC for a server allowed 4K (original), 20 Mbit/s limit")
check(fed._cap_profile(G(max_quality="original"), "2160p.hevc") in ("1440p", "1440p.hevc"), "(2.7.2 compared nominal 25 Mbit/s and gave 1440p; 2.7.4 keeps it HEVC: 1440p.hevc)")
check(fed._cap_profile(G(max_quality="1080p"), "2160p.hevc", uhd) == "1080p", "a 1080p grant still caps a 4K request")
check(fed._cap_profile(G(max_quality="original", max_mbps=5), "2160p.hevc", uhd) in ("1080p", "720p", "1440p") and
      fed._cap_profile(G(max_quality="original", max_mbps=5), "2160p.hevc", uhd) != "2160p.hevc", "a 5 Mbit/s limit lowers it")
tc.remux_ready = lambda it: it.get("id") == 1
check(fed._cap_profile(G(max_quality="original"), "remux", film) == "remux", "original quality grant: remux when the file is ready")
check(fed._cap_profile(G(max_quality="original"), "remux", uhd) == "1080p", "remux of a file that is not ready falls back to a 1080p transcode (not a 409)")
check(fed._cap_profile(G(), "remux", film) == "remux", "a 1080p grant and a 2 Mbit/s 1080p file that fits: remux is allowed")
check(fed._cap_profile(G(max_quality="720p"), "remux", film) == "720p", "a 720p grant does not get a larger original")
check(fed._cap_profile(G(max_mbps=1), "remux", film) == "480p" or fed._cap_profile(G(max_mbps=1), "remux", film) != "remux",
      "the original is not sent over the rate limit")
try:
    fed._cap_profile(G(allow_transcode=0, max_quality="720p"), "720p", film)
    check(False, "originals-only with a capped file is refused")
except HTTPException as e:
    check(e.status_code == 409, "originals-only with a capped file is refused (409)")

print("what the viewer is offered")
o = fed.play_offer(uhd, G(max_quality="original"))
check(o["hires"] == ["2160p", "1440p"] and o["profiles"][:3] == ["1080p", "720p", "480p"], "4K grant, GPU server: 4K, 2K and the normal list (%s %s)" % (o["hires"], o["profiles"]))
check(o["remux"] is False, "no remux until a keyframe plan exists")
o = fed.play_offer(film, G())
check(o["remux"] is True and o["remux_codec"] == "h264" and o["hires"] == [], "2 Mbit/s 1080p film, 1080p grant: original offered, no 4K")
check(o["profiles"] == ["1080p", "720p", "480p", "360p"] or o["profiles"][0] == "1080p", "normal qualities offered (%s)" % o["profiles"])
o = fed.play_offer(uhd, G(max_quality="720p"))
check(o["hires"] == [] and "1080p" not in o["profiles"] and "720p" in o["profiles"], "a 720p grant offers nothing above 720p (%s)" % o["profiles"])
hwaccel.active = lambda: (False, None)
check(fed.play_offer(uhd, G(max_quality="original"))["hires"] == [], "no GPU: no 2K/4K offered")
hwaccel.active = real
o = fed.play_offer(film, G(allow_transcode=0))
check(o["profiles"] == [] and o["remux"] is True, "originals-only: no transcode qualities, the original is offered")

print("the viewing server's check of an offer")
c = fed._clean_offer({"profiles": ["1080p", "9999p", "rm -rf"], "hires": ["2160p", "bogus"], "remux": 1, "remux_codec": "hevc",
                      "hdr": "x" * 80, "hires_kbps": {"2160p": {"h264": "5", "hevc": 7}, "evil": {}}})
check(c["profiles"] == ["1080p"] and c["hires"] == ["2160p"] and c["remux"] is True and c["remux_codec"] == "hevc"
      and len(c["hdr"]) == 24 and c["hires_kbps"] == {"2160p": {"h264": 5, "hevc": 7}}, "unknown names and long strings are dropped")
check(fed._clean_offer(None) is None and fed._clean_offer("x") is None, "an older server sends no offer: None")

print("the ffmpeg command")


def _session(item, profile, stage="full"):
    x = tc.Session.__new__(tc.Session)
    x.item, x.profile, x.audio_idx, x.hw, x.rot = item, profile, 0, ("vaapi", "/dev/dri/renderD128"), 0
    x.base, x.vc = tc.split_profile(profile)
    x.hevc = x.vc == "hevc"
    x.ext = "m4s" if x.hevc else "ts"
    x.stages, x.stage_i = [stage], 0
    x.dir = tc.config.TRANSCODE_DIR / "x"
    return x


def _rate(cmd):
    return int(cmd[cmd.index("-maxrate") + 1].rstrip("k")), int(cmd[cmd.index("-b:v") + 1].rstrip("k")) if "-b:v" in cmd else None


f1 = dict(film, path="/m/f.mp4", width=1920, height=1080)
mx, bv = _rate(_session(f1, "1080p")._cmd(0))
check(mx == 3090 and bv <= 2060 * 1.25, "GPU 1080p of a 2 Mbit/s film: ceiling %sk, target %sk (2.7.2: 8000k, 6400k)" % (mx, bv))
mx, _ = _rate(_session(f1, "720p")._cmd(0))
check(mx == 3090, "720p of the same film: %sk" % mx)
mx, _ = _rate(_session(f1, "480p")._cmd(0))
check(mx == 1500, "480p keeps its own (smaller) ceiling: %sk" % mx)
mx, _ = _rate(_session(f1, "1080p", stage="cpu")._cmd(0))
check(mx == 3090, "CPU 1080p is capped too: %sk" % mx)
big = dict(film, path="/m/b.mp4", width=1920, height=1080, bitrate=12_000_000)
mx, _ = _rate(_session(big, "1080p")._cmd(0))
check(mx == 8000, "a 12 Mbit/s source still gets the normal 8000k ceiling (%sk)" % mx)
mx, _ = _rate(_session(dict(uhd, path="/m/u.mkv"), "2160p")._cmd(0))
check(mx > 10000, "2K / 4K are unchanged by the cap (%sk)" % mx)

print("FAILED: %d" % len(fails) if fails else "ALL PASSED")
sys.exit(1 if fails else 0)
