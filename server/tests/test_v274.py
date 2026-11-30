"""2.7.4 in-process checks: device-aware quality (a phone panel is a soft limit, HEVC only where known smooth, the
shared-title ceiling and the HEVC step-down) and the playback stall reports.

    PYTHONPATH=<site> python3 tests/test_v274.py        (no network, no server, no ffmpeg)
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v274-")
from app import fed, hwaccel, playstats, transcode as tc  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 4), "version is 2.7.4 or later (%s)" % __version__)
aladdin = {"id": 1, "media_type": "video", "kind": "movie", "vcodec": "hevc", "pix_fmt": "yuv420p10le", "duration": 5441,
           "width": 3584, "height": 2160, "bitrate": 6_527_245}

print("a phone panel is a soft limit")
# the S24 Ultra: panel 2340 long in its default FHD+ setting (3120 at full resolution), decoder smooth at 4K
check(tc.device_cap_base(2340, 3840) == "1080p", "hard rule (2.7.3 / other clients): a 2340 px panel is capped at 1080p")
check(tc.device_cap_base(2340, 3840, soft=True) == "1440p", "soft rule: a 2340 px phone panel with a 4K-smooth decoder keeps 2K")
check(tc.device_cap_base(3120, 3840, soft=True) == "1440p", "... and 4K still needs a 4K-sized limit (3120 px panel: 2K)")
check(tc.device_cap_base(2340, 1920, soft=True) == "1080p", "a decoder that is not smooth at 2K keeps 1080p")
check(tc.device_cap_base(1280, 3840, soft=True) == "720p", "a small panel (1280) is not widened")
check(tc.device_cap_base(2340, 0, soft=True) == "1080p", "decoder unknown: no widening")
check(tc.device_cap_base(1920, 3840, soft=False) == "1080p", "a 1080p screen without the soft flag stays 1080p")

print("clamp_profile")
p, cap, ch = tc.clamp_profile("2160p.hevc", aladdin, 2340, 3840, False, soft=True)
check((p, cap, ch) == ("1440p.hevc", "1440p", True), "a phone asking for 4K HEVC gets 2K HEVC (%s)" % ((p, cap, ch),))
p, cap, ch = tc.clamp_profile("1440p.hevc", aladdin, 2340, 3840, False, soft=True)
check((p, ch) == ("1440p.hevc", False), "2K HEVC stays on a phone that may have 2K")
p, cap, ch = tc.clamp_profile("1440p.hevc", aladdin, 2340, 3840, False, soft=True, hevc_ok=False)
check((p, ch) == ("1440p", True), "HEVC not known smooth (a WebView): 2K becomes H.264 2K (MPEG-TS) (%s)" % p)
p, cap, ch = tc.clamp_profile("2160p.hevc", aladdin, 0, 0, False, hevc_ok=False)
check((p, cap, ch) == ("2160p", None, True), "no screen limit and HEVC not smooth: 4K H.264 (%s)" % p)
check(tc.clamp_profile("1080p", aladdin, 2340, 3840, False, True, False) == ("1080p", "1440p", False), "1080p H.264 is left alone")
check(tc.clamp_profile("2160p.hevc", aladdin, 2340, 3840, True, True, True)[0] == "2160p.hevc", "'Quality cap: off' lets 4K through")
check(tc.clamp_profile("remux", aladdin, 2340, 3840, False, True)[0] is None, "a 4K original is refused as remux to a phone capped at 2K")
check(tc.clamp_profile("2160p.hevc", aladdin, 3840, 3840, False, True)[0] == "2160p.hevc", "a 4K screen with a 4K decoder keeps 4K")
check(tc.flag_on("1") and tc.flag_on("true") and not tc.flag_on("0") and not tc.flag_on(""), "query flags")

print("the sharing server's rate step-down keeps HEVC")
real = hwaccel.active
hwaccel.active = lambda: (True, "/dev/dri/renderD128")
G = lambda **k: dict({"max_quality": "original", "allow_transcode": 1, "max_mbps": 20}, **k)
film18 = dict(aladdin, id=2, bitrate=18_000_000)
check(fed._cap_profile(G(), "2160p.hevc", aladdin) == "2160p.hevc", "Aladdin (6.5 Mbit/s source): 4K HEVC is allowed as asked")
check(fed._cap_profile(G(), "2160p", film18) == "1440p", "an H.264 4K request of an 18 Mbit/s source over a 20 Mbit/s limit still steps down to 2K")
got = fed._cap_profile(G(max_mbps=9), "2160p.hevc", film18)
check(got.endswith(".hevc") or got in ("1080p", "720p"), "a 4K HEVC request over the limit steps down to a lower HEVC tier where there is one (%s)" % got)
hwaccel.active = real

print("playback stall reports")
check(playstats.recent(5) == [], "no reports to begin with")
body = {"item": -12, "title": "Aladdin (1992)", "mode": "1440p.hevc", "shared": True, "peer": "North", "reason": "close",
        "device": {"kind": "phone", "webview": True, "ua": "(Linux; Android 14; SM-S928B; wv) AppleWebKit/537.36 Chrome/126", "disp": 2340, "dec": 3840, "hevc": True},
        "play_s": 61.4, "stalls": 7, "stall_s": 12.3, "frags": 30, "frag_ms_avg": 420, "frag_ms_max": 2600, "frag_kbps_avg": 31000,
        "dropped": 310, "frames": 1450, "buffer_s": 3.2, "errors": [{"details": "bufferStalledError", "n": 7, "fatal": False}],
        "secret": "x", "path": "/etc/passwd", "ticket": "abc"}
user = {"id": 5, "username": "alex"}
check(playstats.record(user, body) is True, "a report is kept")
r = playstats.recent(5)[0]
check(r["title"] == "Aladdin (1992)" and r["stalls"] == 7 and r["device"]["webview"] is True and r["errors"][0]["details"] == "bufferStalledError", "the numbers are stored")
check("secret" not in r and "path" not in r and "ticket" not in r, "unknown fields (paths, tickets) are never stored")
check(playstats.record(user, body) is False, "a second report within a few seconds is dropped (rate limit)")
big = dict(body, title="x" * 5000, frames=10 ** 15, errors=[{"details": "y" * 500, "n": 5}] * 50)
playstats._last.clear()
playstats.record(user, big)
r = playstats.recent(1)[0]
check(len(r["title"]) <= 120 and r["frames"] <= 10 ** 8 and len(r["errors"]) <= 8 and len(r["errors"][0]["details"]) <= 40, "oversized values are cut")
check(playstats.summary()["with_problems"] >= 1, "the summary counts reports with problems")
f = Path(os.environ["MS_DATA_DIR"]) / "playback-reports.jsonl"
check(f.exists() and len(f.read_text().splitlines()) == 2, "reports are kept in data/playback-reports.jsonl (no database change)")
playstats._recent.clear(); playstats._loaded[0] = False
check(len(playstats.recent(10)) == 2, "they survive a restart")

print("FAILURES: %d" % len(fails) if fails else "ALL PASSED")
sys.exit(1 if fails else 0)
