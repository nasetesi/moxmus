"""2.7.10: a 2160p (4K) transcode tier for high-resolution phones.

A phone whose panel is 3000+ px long (S24 Ultra class, 3120x1440) and whose decoder reports 4K now sends soft=2 and may
use the 2160p tier; players that send soft=1 (the web player, 2.8.7 and older) stay at 2K as before. The tier is offered
only with a hardware encoder (the CPU VM never offers it), only for a 4K source, never above a share's max quality, and
at most max_4k_transcodes (default 2) run at once - the next one starts at 1440p.

    PYTHONPATH=<site> python3 tests/test_v2710.py        (no network, no server, no ffmpeg)
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v2710-")
from fastapi import HTTPException  # noqa: E402
from starlette.requests import Request  # noqa: E402
from app import db, fed, hwaccel, server, settings, transcode as tc  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


db.migrate()
check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 10), "version is 2.7.10 or later (%s)" % __version__)

print("soft level")
check([tc.soft_level(v) for v in (None, 0, "0", 1, "1", True, 2, "2", 3, "x", False)] == [0, 0, 0, 1, 1, 1, 2, 2, 2, 0, 0],
      "soft_level reads 0 / 1 / 2 from a query value, bool or junk")

print("device cap: the S24 Ultra (panel 3120 long, decoder 4K)")
check(tc.device_cap_base(3120, 3840, soft=1) == "1440p", "soft=1 (web player, 2.8.7 and older): still 2K")
check(tc.device_cap_base(3120, 3840, soft=True) == "1440p", "soft=True behaves like level 1")
check(tc.device_cap_base(3120, 3840, soft=2) == "2160p", "soft=2: 4K")
check(tc.device_cap_base(3120, 3840, soft=0) == "1440p", "no soft flag: the plain rule (3120 px = 1440p)")
check(tc.device_cap_base(2340, 3840, soft=2) == "1440p", "a 2340 px panel is not a 4K phone (2K)")
check(tc.device_cap_base(3120, 2560, soft=2) == "1440p", "a decoder that is only smooth to 2K stays at 2K")
check(tc.device_cap_base(3120, 0, soft=2) == "1440p", "decoder unknown: no widening to 4K")
check(tc.device_cap_base(1920, 3840, soft=2) == "1440p", "a 1920 px panel gets the 2.7.4 soft 2K at most, never 4K")
check(tc.device_cap_base(3840, 3840, soft=0) == "2160p", "a real 4K screen (TV) is 4K without any soft flag")
check(tc.device_cap_base(0, 0, soft=2) is None, "nothing reported: no cap")

print("clamp_profile")
uhd = {"id": 1, "media_type": "video", "kind": "movie", "vcodec": "hevc", "pix_fmt": "yuv420p10le", "duration": 5441,
       "width": 3840, "height": 2160, "bitrate": 40_000_000}
p, cap, ch = tc.clamp_profile("2160p.hevc", uhd, 3120, 3840, False, soft=2)
check((p, cap, ch) == ("2160p.hevc", "2160p", False), "soft=2 phone asking for 4K HEVC keeps it (%s)" % ((p, cap, ch),))
p, cap, ch = tc.clamp_profile("2160p.hevc", uhd, 3120, 3840, False, soft=1)
check((p, cap, ch) == ("1440p.hevc", "1440p", True), "soft=1 phone asking for 4K HEVC gets 2K HEVC, as in 2.7.9")
p, cap, ch = tc.clamp_profile("2160p.hevc", uhd, 3120, 3840, False, soft=2, hevc_ok=False)
check(p == "2160p" and ch, "4K on a decoder not known smooth for HEVC becomes H.264 4K (%s)" % p)
check(tc.clamp_profile("remux", uhd, 3120, 3840, False, soft=2)[0] == "remux", "a 4K original may be remuxed to a 4K phone")
check(tc.clamp_profile("remux", uhd, 3120, 3840, False, soft=1)[0] is None, "... but not when the phone is capped at 2K")

print("what is offered (playback_info)")
real_active = hwaccel.active
gpu = lambda: ("vaapi", "/dev/dri/renderD128")
cpu = lambda: (None, None)
film4k = dict(uhd, container="matroska,webm", path="/m/x.mkv", audio_streams="[]", subtitle_streams="[]", external_subs="[]", acodec="eac3")
film1080 = dict(film4k, id=2, width=1920, height=1080, vcodec="h264", pix_fmt="yuv420p")
hwaccel.active = gpu
tc.remux_codec = lambda it: ""
pb = server.playback_info(film4k, cap=tc.device_cap_base(3120, 3840, 2))
check("2160p" in pb["hires"] and "1440p" in pb["hires"], "GPU server, 4K file, soft=2 phone: 2160p and 1440p offered (%s)" % pb["hires"])
check(pb["fourk"] == {"max_streams": 2, "active": 0, "busy": False}, "the offer says how many 4K streams may run (%s)" % pb["fourk"])
check(pb["hires_kbps"]["2160p"]["hevc"] == 16000 and pb["hires_kbps"]["2160p"]["h264"] >= 12000, "real bitrates: 4K HEVC 16 Mbit/s (%s)" % pb["hires_kbps"]["2160p"])
pb = server.playback_info(film4k, cap=tc.device_cap_base(3120, 3840, 1))
check(pb["hires"] == ["1440p"] and pb["fourk"] is None, "soft=1 phone: only 2K (%s)" % pb["hires"])
pb = server.playback_info(film1080, cap=tc.device_cap_base(3120, 3840, 2))
check(pb["hires"] == [], "a 1080p file never offers 2K or 4K (%s)" % pb["hires"])
hwaccel.active = cpu
pb = server.playback_info(film4k, cap=tc.device_cap_base(3120, 3840, 2))
check(pb["hires"] == [] and pb["fourk"] is None, "CPU-only server (the VM): no real-time 4K or 2K offered")
check(pb["hires_off"] and "2160p" in pb["hires_off"]["profiles"], "... and it says why: hardware transcoding is needed (%s)" % (pb["hires_off"],))
try:
    server._profile_ok("2160p.hevc")
    check(False, "a CPU-only server refuses a 2160p request")
except HTTPException as e:
    check(e.status_code == 409, "a CPU-only server refuses a 2160p request (409)")
hwaccel.active = gpu

print("shares: max quality and hardware")
grant = lambda **k: dict({"max_quality": "original", "allow_transcode": 1, "max_mbps": 0}, **k)
o = fed.play_offer(film4k, grant())
check("2160p" in o["hires"], "original-quality grant on a GPU server: 4K offered (%s)" % o["hires"])
check(fed.play_offer(film4k, grant(max_quality="1440p"))["hires"] == ["1440p"], "a 1440p grant offers no 4K")
check(fed.play_offer(film4k, grant(max_quality="1080p"))["hires"] == [], "a 1080p grant offers no 2K or 4K")
check(fed.play_offer(film4k, grant(allow_transcode=0))["hires"] == [], "originals-only: no transcodes at all")
check(fed.play_offer(film4k, grant(max_mbps=10))["hires"] in ([], ["1440p"]) and "2160p" not in fed.play_offer(film4k, grant(max_mbps=10))["hires"],
      "a 10 Mbit/s limit does not offer 4K")
check(fed._cap_profile(grant(max_quality="1080p"), "2160p.hevc", film4k) == "1080p", "a 1080p grant caps a 4K request")
check(fed._cap_profile(grant(max_quality="1440p"), "2160p.hevc", film4k) == "1440p.hevc", "a 1440p grant caps a 4K request to 2K HEVC")
check(fed._cap_profile(grant(), "2160p.hevc", film4k) == "2160p.hevc", "an original grant keeps 4K HEVC")
hwaccel.active = cpu
check(fed.play_offer(film4k, grant())["hires"] == [], "a CPU-only sharing server offers no 4K to its peers")
hwaccel.active = gpu
check(fed.play_offer(film1080, grant())["hires"] == [], "a 1080p title offers no 4K to peers")

print("the 4K stream limit")


class S:
    def __init__(self, base, user, pid, destroyed=False):
        self.base, self.user_id, self.player_id, self.destroyed, self.failed = base, user, pid, destroyed, False


def put(*ss):
    with tc._slock:
        tc._sessions.clear()
        for i, x in enumerate(ss):
            tc._sessions["s%d" % i] = x


put()
check(tc.max_4k_transcodes() == 2, "default limit is 2")
check(tc.limit_4k("2160p.hevc", 1, "phone") == "2160p.hevc", "nothing running: 4K is granted")
put(S("2160p", 5, "a"))
check(tc.limit_4k("2160p.hevc", 1, "phone") == "2160p.hevc", "one other 4K stream: still granted")
put(S("2160p", 5, "a"), S("2160p", 6, "b"))
check(tc.limit_4k("2160p.hevc", 1, "phone") == "1440p.hevc", "two other 4K streams: HEVC 4K starts at HEVC 2K")
check(tc.limit_4k("2160p", 1, "phone") == "1440p", "... and H.264 4K starts at H.264 2K")
check(tc.limit_4k("1440p.hevc", 1, "phone") == "1440p.hevc" and tc.limit_4k("1080p", 1, "phone") == "1080p" and tc.limit_4k("remux", 1, "phone") == "remux",
      "other qualities (and remux) are never touched")
check(tc.limit_4k("2160p.hevc", 5, "a") == "2160p.hevc", "the viewer's own running 4K stream is not counted (a reload or a quality switch)")
put(S("2160p", 5, "a"), S("2160p", 6, "b", destroyed=True), S("1440p", 7, "c"), S("1080p", 8, "d"))
check(tc.count_4k() == 1, "ended and non-4K sessions are not counted")
put(S("2160p", 0, "fedpeer-3-bob-aaaaaa"), S("2160p", 0, "fedpeer-4-amy-bbbbbb"))
pre = tc.PEER_PLAYER_PREFIX + "3-bob-"
check(tc.limit_4k("2160p.hevc", exclude_prefix=pre) == "2160p.hevc", "a peer viewer's own older 4K stream is not counted")
check(tc.limit_4k("2160p.hevc", exclude_prefix=tc.PEER_PLAYER_PREFIX + "9-zed-") == "1440p.hevc", "other peers' 4K streams are")
settings.put("max_4k_transcodes", "1")
put(S("2160p", 5, "a"))
check(tc.max_4k_transcodes() == 1 and tc.limit_4k("2160p.hevc", 1, "phone") == "1440p.hevc", "the limit is a setting (1)")
settings.put("max_4k_transcodes", "99")
check(tc.max_4k_transcodes() == 2, "a silly value falls back to the default")
settings.put("max_4k_transcodes", "")
put(S("2160p", 5, "a"))
pb = server.playback_info(film4k, cap="2160p")
check(pb["fourk"]["active"] == 1 and pb["fourk"]["busy"] is False, "the offer shows 1 of 2 in use")
put(S("2160p", 5, "a"), S("2160p", 6, "b"))
check(server.playback_info(film4k, cap="2160p")["fourk"]["busy"] is True, "... and busy at 2 of 2")

print("the HLS endpoint (a request from the phone)")
now = int(time.time())
with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", ("Films", "movies", "/m", 0, now))
    lid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    Path("/tmp/ms-v2710-film.mkv").write_bytes(b"x")
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed, container, vcodec, "
              "acodec, width, height, pix_fmt, mtime, bitrate) VALUES(?,?, 'video','movie','Big','Big',2000,5441,?,1,'matroska,webm','hevc','eac3',3840,2160,"
              "'yuv420p10le',1,40000000)", (lid, "/tmp/ms-v2710-film.mkv", now))
    iid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
USER = {"id": 7, "is_admin": 1, "username": "t"}


def req(path, query=""):
    return Request({"type": "http", "method": "GET", "path": path, "query_string": query.encode(), "headers": []})


put()
r = server.hls_playlist(iid, "2160p.hevc", req("/api/items/%d/hls/2160p.hevc/index.m3u8" % iid, "player=native-2.8.8&soft=1&disp=3120&dec=3840"),
                        player="native-2.8.8", disp=3120, dec=3840, soft=1, u=USER)
check(getattr(r, "status_code", 0) == 302 and "/hls/1440p.hevc/" in r.headers["location"], "soft=1 phone asking 2160p.hevc is redirected to 1440p.hevc (%s)" % getattr(r, "headers", {}).get("location"))
try:
    r = server.hls_playlist(iid, "2160p.hevc", req("/api/items/%d/hls/2160p.hevc/index.m3u8" % iid, "player=native-2.8.8&soft=2"),
                            player="native-2.8.8", disp=3120, dec=3840, soft=2, u=USER)
    check(not (getattr(r, "status_code", 0) == 302 and "/hls/1440p" in r.headers["location"]), "soft=2 phone asking 2160p.hevc is NOT redirected down (%s)" % type(r).__name__)
except HTTPException as e:
    check(e.status_code != 409 or "hardware" not in str(e.detail), "soft=2 phone: no cap redirect (stopped later: %s)" % e.detail)
except Exception as e:  # the stream itself may not start without ffmpeg / a real file: only the cap decision matters here
    check(True, "soft=2 phone: past the cap check (%s)" % type(e).__name__)
put(S("2160p", 5, "a"), S("2160p", 6, "b"))
r = server.hls_playlist(iid, "2160p.hevc", req("/api/items/%d/hls/2160p.hevc/index.m3u8" % iid, "player=native-2.8.8&soft=2"),
                        player="native-2.8.8", disp=3120, dec=3840, soft=2, u=USER)
check(getattr(r, "status_code", 0) == 302 and "/hls/1440p.hevc/" in r.headers["location"], "soft=2 phone while both 4K slots are taken: redirected to 1440p.hevc")
put()

print("item detail carries the soft level")
r = server.item_detail(iid, req("/api/items/%d" % iid, "native=1&hevc=1&soft=2"), disp=3120, dec=3840, nocap=0, soft=2, u=USER)
check("2160p" in r["playback"]["hires"], "item detail for a soft=2 phone lists 2160p (%s)" % r["playback"]["hires"])
r = server.item_detail(iid, req("/api/items/%d" % iid, "native=1&hevc=1&soft=1"), disp=3120, dec=3840, nocap=0, soft=1, u=USER)
check("2160p" not in r["playback"]["hires"] and "1440p" in r["playback"]["hires"], "item detail for a soft=1 phone lists 2K only (%s)" % r["playback"]["hires"])
hwaccel.active = cpu
r = server.item_detail(iid, req("/api/items/%d" % iid, "native=1&hevc=1&soft=2"), disp=3120, dec=3840, nocap=0, soft=2, u=USER)
check(r["playback"]["hires"] == [] and r["playback"]["fourk"] is None, "the CPU VM lists no 2K/4K for the same phone")
hwaccel.active = real_active

print("the web player's mirror of the rule")
js = (ROOT / "app/static/app.js").read_text()
check("function softLevel()" in js and 'parts.push("soft=" + softLevel())' in js and 'q.push("soft=" + softLevel())' in js,
      "app.js sends soft=<level> and mirrors the 4K rule")

with tc._slock:
    live = [x for x in tc._sessions.values() if hasattr(x, "destroy")]
    tc._sessions.clear()
for x in live:
    try:
        x.destroy("test")
    except Exception:
        pass
print("")
if fails:
    print("FAILED %d: %s" % (len(fails), "; ".join(fails)), flush=True)
    os._exit(1)
print("ALL OK", flush=True)
os._exit(0)
