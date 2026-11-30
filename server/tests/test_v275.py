"""2.7.5 in-process checks: subtitles on shared titles. The track list the sharing server offers, what the viewing server
accepts, the signed WebVTT call, the burned-in image subtitle in a ticket, and the cache.

    PYTHONPATH=<site> python3 tests/test_v275.py        (no network, no server, no ffmpeg)
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v275-")
from fastapi import HTTPException  # noqa: E402
from app import config, db, fed, hwaccel, subtracks  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg)
    if not cond:
        fails.append(msg)


def raises(fn, code):
    try:
        fn()
    except HTTPException as e:
        return e.status_code == code
    return False


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 5), "version is 2.7.5 or later (%s)" % __version__)
db.migrate()
now = int(time.time())

# --- the track list: Aladdin (1992) has one SRT and several PGS; Aladdin (2019) has only PGS
al92 = {"subtitle_streams": json.dumps([
    {"index": 2, "lang": "eng", "codec": "subrip", "text": True, "title": "English-SRT"},
    {"index": 3, "lang": None, "codec": "hdmv_pgs_subtitle", "text": False, "title": None},
    {"index": 4, "lang": "fre", "codec": "hdmv_pgs_subtitle", "text": False, "title": "French"}]),
    "external_subs": json.dumps([{"label": "English (file)", "file": "aladdin.en.srt"}])}
print("the track list")
tr = subtracks.tracks(al92)
check([t["key"] for t in tr] == ["e0", "s2", "s3", "s4"], "sidecar file first, then the embedded tracks (%s)" % [t["key"] for t in tr])
check(tr[1]["kind"] == "text" and tr[1]["burn"] is False and tr[1]["label"] == "English-SRT", "an SRT is a text track, shown as it is named")
check(tr[2]["kind"] == "image" and tr[2]["burn"] is True and tr[2]["label"] == "Track 3 (PGS)", "an unnamed PGS track is 'Track 3 (PGS)' and is burned in")
check(tr[3]["label"] == "French (PGS)" and tr[3]["lang"] == "fre", "a named PGS track keeps its name and language")
check(subtracks.tracks({"subtitle_streams": None, "external_subs": None}) == [], "a title with no subtitles has an empty list (10,000 B.C.)")
check(subtracks.tracks({"subtitle_streams": "not json", "external_subs": None}) == [], "a broken scan value does not raise")

print("what the viewing server accepts")
c = subtracks.clean(tr + [{"key": "../../etc/passwd", "label": "x"}, {"key": "s99999999999", "label": "x"}, "junk", {"key": "x1"},
                          {"key": "s7", "label": "L" * 500, "lang": "e" * 40, "kind": "weird"}])
check([t["key"] for t in c] == ["e0", "s2", "s3", "s4", "s7"], "only well-formed keys are kept (%s)" % [t["key"] for t in c])
check(len(c[-1]["label"]) <= 80 and len(c[-1]["lang"]) <= 8 and c[-1]["kind"] == "text" and c[-1]["burn"] is False, "long strings are cut, an unknown kind is text")
check(subtracks.clean(None) == [] and subtracks.clean({"a": 1}) == [] and len(subtracks.clean([{"key": "s%d" % i} for i in range(200)])) == 64,
      "garbage gives an empty list; at most 64 tracks")
o = fed._clean_offer({"profiles": ["1080p"], "subtitles": tr})
check([t["key"] for t in o["subtitles"]] == ["e0", "s2", "s3", "s4"], "the play offer carries the tracks to the viewer")
check(fed._clean_offer({"profiles": ["1080p"]})["subtitles"] == [], "an older sharing server (no list) gives none, as before")

print("the sharing server: offer, grant and signed WebVTT")
with db.tx() as cx:
    cx.execute("INSERT INTO libraries(name, kind, path, created_at) VALUES('Movies','movies','/m',?)", (now,))
    lid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO items(library_id, path, media_type, kind, title, added_at, vcodec, acodec, height, width, duration, subtitle_streams, external_subs) "
               "VALUES(?,?,'video','movie','Aladdin',?,'hevc','aac',2160,3840,5400,?,?)", (lid, "/m/a.mkv", now, al92["subtitle_streams"], al92["external_subs"]))
    iid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO items(library_id, path, media_type, kind, title, added_at, vcodec, acodec, height, width, duration) "
               "VALUES(?,?,'video','movie','Ten',?,'h264','aac',1080,1920,6000)", (lid, "/m/t.mp4", now))
    tid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO libraries(name, kind, path, created_at) VALUES('Other','movies','/o',?)", (now,))
    lid2 = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO items(library_id, path, media_type, kind, title, added_at) VALUES(?,?,'video','movie','Hidden',?)", (lid2, "/o/h.mp4", now))
    hid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO peers(server_id, pubkey, direction, status, name, ticket_epoch) VALUES('s1','pk','incoming','active','Harbor',0)")
    pid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO peer_grants(peer_id, library_id, can_stream, max_quality, allow_transcode, max_mbps, max_streams) VALUES(?,?,1,'original',1,20,3)", (pid, lid))
peer = dict(db.row("SELECT * FROM peers WHERE id=?", (pid,)))
it = dict(db.row("SELECT * FROM items WHERE id=?", (iid,)))
real = hwaccel.active
hwaccel.active = lambda: (True, "/dev/dri/renderD128")
off = fed.play_offer(it, dict(db.row("SELECT * FROM peer_grants WHERE peer_id=?", (pid,))))
check([t["key"] for t in off["subtitles"]] == ["e0", "s2", "s3", "s4"], "play_offer lists the title's tracks")
check(fed.play_offer(dict(db.row("SELECT * FROM items WHERE id=?", (tid,))), {"max_quality": "1080p", "allow_transcode": 1})["subtitles"] == [], "a title without subtitles offers none")
fed.SUB_PROVIDER["get"] = lambda item, key: (200, b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n") if key == "s2" else (202, b"WEBVTT\n\n")
st, data = fed.fed_subtitle(peer, iid, "s2")
check(st == 200 and data.startswith(b"WEBVTT"), "a granted peer gets the WebVTT of a text track")
check(fed.fed_subtitle(peer, iid, "e0")[0] == 202, "a track still being made answers 202 (the viewer retries)")
check(raises(lambda: fed.fed_subtitle(peer, hid, "s2"), 403), "a title in a library that is not shared with the peer: refused (403)")
check(raises(lambda: fed.fed_subtitle(peer, 999999, "s2"), 404), "no such title: 404")
check(raises(lambda: fed.fed_subtitle(peer, iid, "../x"), 404), "a bad key: 404")
with db.tx() as cx:
    cx.execute("UPDATE peer_grants SET can_stream=0 WHERE peer_id=?", (pid,))
check(raises(lambda: fed.fed_subtitle(peer, iid, "s2"), 403), "a share that does not allow streaming gives no subtitles either")
with db.tx() as cx:
    cx.execute("UPDATE peer_grants SET can_stream=1 WHERE peer_id=?", (pid,))

print("the ticket: a burned-in image subtitle")
tk = fed.issue_ticket(peer, {"item": iid, "profile": "1080p", "remote_user": "u1", "burn": 3})
t = fed.get_ticket(tk["ticket"])
check(t["burn"] == 3 and t["profile"] == "1080p", "burn=3 (a PGS track) is carried in the ticket")
tk = fed.issue_ticket(peer, {"item": iid, "profile": "1080p", "remote_user": "u1", "burn": 2})
check(fed.get_ticket(tk["ticket"])["burn"] == 0, "burn of a text track is ignored (it is sent as WebVTT instead)")
tk = fed.issue_ticket(peer, {"item": iid, "profile": "1080p", "remote_user": "u1", "burn": 77})
check(fed.get_ticket(tk["ticket"])["burn"] == 0, "burn of a stream the title does not have is ignored")
tk = fed.issue_ticket(peer, {"item": iid, "profile": "remux", "remote_user": "u1", "burn": 4})
check(fed.get_ticket(tk["ticket"])["burn"] == 4 and fed.get_ticket(tk["ticket"])["profile"] != "remux", "an original (remux) request with a burned-in subtitle becomes a transcode")
tk = fed.issue_ticket(peer, {"item": iid, "profile": "1080p", "remote_user": "u1"})
check(fed.get_ticket(tk["ticket"])["burn"] == 0, "no burn asked: none")
with db.tx() as cx:
    cx.execute("UPDATE peer_grants SET allow_transcode=0 WHERE peer_id=?", (pid,))
check(raises(lambda: fed.issue_ticket(peer, {"item": iid, "profile": "1080p", "remote_user": "u2", "burn": 3}), 409),
      "a share that does not allow transcoding refuses a burned-in subtitle (409)")
hwaccel.active = real

print("the viewing server: signed fetch, cache, limits")
from app import auth  # noqa: E402
auth.create_user("viewer-test", "TestPass14!", is_admin=True)
uid = db.row("SELECT id FROM users WHERE username='viewer-test'")["id"]
with db.tx() as cx:
    cx.execute("INSERT INTO peers(server_id, pubkey, direction, status, name, url, remote_state) VALUES('s2','pk2','outgoing','active','North','https://192.0.2.10','ok')")
    pid2 = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind) VALUES(?,?,?,?)", (pid2, 5, "North movies", "movies"))
    rlid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
    cx.execute("INSERT INTO remote_items(remote_library_id, remote_item_id, kind, title, added_at) VALUES(?,?,?,?,?)", (rlid, 1731, "movie", "Aladdin", now))
    riid = cx.execute("SELECT last_insert_rowid()").fetchone()[0]
user = dict(db.row("SELECT * FROM users WHERE id=?", (uid,)))
calls = []


def fake_call(url, method, path, query="", obj=None, timeout=20, extra_headers=None, meta=None):
    calls.append(path)
    if path.endswith("/s2.vtt"):
        return 200, b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi\n", {}
    if path.endswith("/s3.vtt"):
        return 202, b"WEBVTT\n\n", {}
    if path.endswith("/s4.vtt"):
        return 200, b"<html>not vtt</html>", {}
    raise fed.FedError(404, "none")


fed_call, fed.call = fed.call, fake_call
try:
    st, data = fed.remote_subtitle(user, -riid, "s2")
    check(st == 200 and b"Hi" in data and calls[-1] == "/api/fed/items/1731/subs/s2.vtt", "the track is fetched from the sharing server with the signed call")
    n = len(calls)
    st, data = fed.remote_subtitle(user, -riid, "s2")
    check(st == 200 and len(calls) == n, "the second request is served from this server's cache (no second call)")
    check((config.DATA_DIR / "peer-subs" / ("%d-1731-s2.vtt" % pid2)).is_file(), "kept in data/peer-subs")
    check(fed.remote_subtitle(user, -riid, "s3")[0] == 202 and not (config.DATA_DIR / "peer-subs" / ("%d-1731-s3.vtt" % pid2)).exists(),
          "'being made' answers 202 and is not cached")
    check(raises(lambda: fed.remote_subtitle(user, -riid, "s4"), 502), "an answer that is not WebVTT is refused (502)")
    check(raises(lambda: fed.remote_subtitle(user, -riid, "s5"), 404), "a track the other server does not have: 404")
    n = len(calls)
    check(raises(lambda: fed.remote_subtitle(user, -riid, "s5"), 404) and len(calls) == n, "a miss is remembered for a minute (no hammering)")
    check(raises(lambda: fed.remote_subtitle(user, -999999, "s2"), 404), "no such shared title: 404")
finally:
    fed.call = fed_call

print("FAILURES: %d" % len(fails) if fails else "ALL PASSED")
sys.exit(1 if fails else 0)
