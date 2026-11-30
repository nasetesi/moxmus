"""2.7.8: shared HLS playlists honor start= so a mid-watch resume does not
kick off ffmpeg at segment 0 (which made ExoPlayer seek and restart a 2K HEVC
encode before the first segment was ready).

    PYTHONPATH=<site with fastapi> python3 tests/test_v278.py

Made-up logins only. No ffmpeg, no outside network.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v278-")
os.environ["MS_DATA_DIR"] = TMP + "/data"

from app import transcode, fed  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 8), "version is 2.7.8 or later (%s)" % __version__)
check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 8), "version is 2.7.8 or later")


def test_playlist_omits_segments_before_start():
    pl = transcode.playlist({"duration": 100}, start=10)
    check("#EXT-X-MEDIA-SEQUENCE:10" in pl, "playlist MEDIA-SEQUENCE is the resume start")
    check("seg0.ts" not in pl and "seg9.ts" not in pl, "playlist does not list segments before start")
    check("seg10.ts" in pl and "seg11.ts" in pl, "playlist lists segments from start onward")
    pl0 = transcode.playlist({"duration": 20}, start=0)
    check("#EXT-X-MEDIA-SEQUENCE:0" in pl0 and "seg0.ts" in pl0, "start=0 still lists from the beginning")
    fmp4 = transcode.playlist({"duration": 80}, fmp4_init="init.mp4", start=1124)
    # duration 80s / 2s = 40 segs, start is clamped
    check("seg0.m4s" not in fmp4, "fMP4 playlist also omits pre-start segments")


class _Url:
    def __init__(self, query):
        self.query = query


class _Req:
    def __init__(self, query, params=None):
        self.url = _Url(query)
        self.query_params = params if params is not None else dict(
            p.split("=", 1) for p in query.split("&") if "=" in p
        )


def test_with_request_query():
    src = "/api/sharing/proxy/ticket/index.m3u8"
    out = fed.with_request_query(src, _Req("start=1124&audio=0&player=native-283"))
    check(out == src + "?start=1124&audio=0&player=native-283",
          "proxy redirect keeps start= on the query string")
    abs_src = "http://192.0.2.10:8099/api/fed/play/ticket/index.m3u8"
    out = fed.with_request_query(abs_src, _Req("start=232"))
    check(out == abs_src + "?start=232", "direct peer URL keeps start=")
    already = abs_src + "?player=native-283"
    out = fed.with_request_query(already, _Req("start=232"))
    check(out == already + "&start=232", "existing query uses &")
    check(fed.with_request_query(src, _Req("")) == src, "empty query is unchanged")
    check(fed.with_request_query("", _Req("start=1")) == "", "empty src is unchanged")


def test_play_index_honors_start():
    captured = {}

    def fake_peer(t, start=0):
        captured["start"] = start
        sess = mock.Mock()
        sess.start_seg = start
        item = {"id": 7, "duration": 3000, "path": "/x/movie.mkv"}
        return item, sess, transcode

    ticket = {"profile": "1440p.hevc", "item_id": 7, "peer_id": 1, "burn": 0}
    req = _Req("start=1124&audio=0", {"start": "1124", "audio": "0"})
    with mock.patch.object(fed, "get_ticket", return_value=ticket), \
         mock.patch.object(fed, "_peer_session", side_effect=fake_peer), \
         mock.patch.object(fed, "_play_cors", return_value={}), \
         mock.patch.object(fed, "_rewrite_playlist", side_effect=lambda text, prefix: text), \
         mock.patch.object(transcode, "remux_bounds", return_value=None), \
         mock.patch.object(transcode, "remux_codec", return_value="hevc"):
        resp = fed.play_index("tok", req)
    body = resp.body.decode() if hasattr(resp, "body") else str(resp)
    check(captured.get("start") == 1124, "play_index kicks off at start=1124, not 0")
    check("#EXT-X-MEDIA-SEQUENCE:1124" in body, "shared playlist MEDIA-SEQUENCE is 1124")
    check("seg0.m4s" not in body and "seg0.ts" not in body, "shared playlist does not advertise seg0")
    check("seg1124.m4s" in body or "seg1124.ts" in body, "shared playlist starts at seg 1124")

    req0 = _Req("", {})
    captured.clear()
    with mock.patch.object(fed, "get_ticket", return_value=ticket), \
         mock.patch.object(fed, "_peer_session", side_effect=fake_peer), \
         mock.patch.object(fed, "_play_cors", return_value={}), \
         mock.patch.object(fed, "_rewrite_playlist", side_effect=lambda text, prefix: text), \
         mock.patch.object(transcode, "remux_bounds", return_value=None):
        fed.play_index("tok", req0)
    check(captured.get("start") == 0, "a playlist with no start= still begins at 0")


test_playlist_omits_segments_before_start()
test_with_request_query()
test_play_index_honors_start()

print()
if fails:
    print("%d failed:" % len(fails))
    for m in fails:
        print(" -", m)
    sys.exit(1)
print("all checks passed")
