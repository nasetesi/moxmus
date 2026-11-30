"""2.7.7: shared plays show up in Activity on both the viewing server and the sharer's Now list.

The viewing server used to skip Activity for /api/items/-N/... (the request guard only matched
positive ids, and start_remote_play never called touch). The sharer's Now list counted peer
streams but did not list them.

    PYTHONPATH=<site with fastapi/uvicorn/requests> python3 tests/test_v277.py

Made-up logins only. The server runs in this process on 127.0.0.1 (no ffmpeg, no outside network).
"""
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v277-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
import requests  # noqa: E402
import uvicorn  # noqa: E402
from app import auth, db, fed, guard, server, useractivity  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 7), "version is 2.7.7 or later (%s)" % __version__)
check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 7), "version is 2.7.7 or later")

# regexes accept negative (shared) item ids and still accept local ones
for name, path, expect in (
    ("RE_ITEM", "/api/items/-12/progress", True),
    ("RE_PROGRESS", "/api/items/-12/progress", True),
    ("RE_STOP", "/api/items/-12/stop", True),
    ("RE_FILE", "/api/items/-12/file", True),
    ("RE_HLS", "/api/items/-12/hls/1080p/index.m3u8", True),
    ("RE_HLS", "/api/items/-12/hls/1080p/seg0.ts", True),
    ("RE_ITEM", "/api/items/7/progress", True),
    ("RE_PROGRESS", "/api/items/7/progress", True),
    ("RE_ITEM", "/api/items/abc", False),
    ("RE_PROGRESS", "/api/items/12/hls/1080p/index.m3u8", False),
):
    m = getattr(guard, name).match(path)
    check(bool(m) is expect, "%s %s %s" % (name, "matches" if expect else "ignores", path))
    if expect and m and path.startswith("/api/items/-"):
        check(int(m.group(1)) < 0, "%s captured a negative id from %s" % (name, path))

db.migrate()
now = int(time.time())
auth.create_user("admin", "TestPass14!", is_admin=True)
auth.create_user("limited", "TestLimit14!", is_admin=False, all_libraries=False, libraries=[])
with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)",
              ("Movies", "movies", TMP, 0, now))
    lib1 = c.execute("SELECT id FROM libraries").fetchone()[0]
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed) "
              "VALUES(?,?, 'video','movie',?,?,?,8,?,0)", (lib1, "/x/Local.mp4", "Local Film", "Local Film", 2000, now))
    local_id = c.execute("SELECT id FROM items").fetchone()[0]
    c.execute("INSERT INTO peers(server_id, name, url, pubkey, direction, status, created_at) VALUES(?,?,?,?,?,?,?)",
              ("peer-harbor", "Harbor", "http://192.0.2.10:8099", "testkey", "both", "active", now))
    peer_id = c.execute("SELECT id FROM peers WHERE server_id='peer-harbor'").fetchone()[0]
    c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count) VALUES(?,?,?,?,?)",
              (peer_id, 9, "Harbor Movies", "movies", 1))
    rl_id = c.execute("SELECT id FROM remote_libraries").fetchone()[0]
    c.execute("INSERT INTO remote_items(remote_library_id, remote_item_id, kind, title, year, sort_title, duration, added_at) "
              "VALUES(?,?, 'movie',?,?,?,?,?)", (rl_id, 77, "Shared Movie", 2019, "Shared Movie", 120, now))
    ri_id = c.execute("SELECT id FROM remote_items").fetchone()[0]
    c.execute("INSERT INTO peer_streams(jti, peer_id, remote_user, display, item_id, profile, started_at, last_seen) "
              "VALUES(?,?,?,?,?,?,?,?)", ("jti-live-1", peer_id, "uab12", "Alex", local_id, "1080p", now, now))

# item_brief resolves a shared (negative) id
brief = guard.item_brief(-ri_id)
check(brief is not None and brief.get("title") == "Shared Movie", "item_brief finds a shared title by negative id")
check(brief and brief.get("id") == -ri_id, "item_brief keeps the negative API id")
check(brief and int(brief.get("library_id") or 0) < 0, "item_brief uses a negative library_id for a shared title")
check(guard.item_brief(local_id) and guard.item_brief(local_id)["title"] == "Local Film", "item_brief still finds a local title")
check(guard.item_brief(-99999) is None, "item_brief returns None for a missing shared id")

# sharer Now lists the live peer stream (this used to be only a count on the dashboard)
peers_now = fed.now_playing_peers()
check(len(peers_now) == 1, "now_playing_peers lists the live inbound stream")
check(peers_now and peers_now[0].get("shared") is True, "peer now-row is marked shared")
check(peers_now and peers_now[0].get("jti") == "jti-live-1", "peer now-row carries jti")
check(peers_now and "Alex" in (peers_now[0].get("username") or "") and "Harbor" in (peers_now[0].get("username") or ""),
      "peer now-row names the remote viewer and the peer")
check(peers_now and (peers_now[0].get("item") or {}).get("title") == "Local Film", "peer now-row has the local title")
merged = fed.merge_now_playing()
check(any(r.get("jti") == "jti-live-1" for r in merged), "merge_now_playing includes the inbound stream")

def _port():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


PORT = _port()
BASE = "http://127.0.0.1:%d" % PORT
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning"), daemon=True).start()
for _ in range(100):
    try:
        requests.get(BASE + "/api/health", timeout=0.3)
        break
    except Exception:
        time.sleep(0.1)
else:
    raise SystemExit("server did not start")


def login(u, p):
    r = requests.post(BASE + "/api/login", json={"username": u, "password": p})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def H(tok):
    return {"Authorization": "Bearer " + tok}


admin, limited = login("admin", "TestPass14!"), login("limited", "TestLimit14!")

# Activity Now (admin) includes the inbound peer stream
r = requests.get(BASE + "/api/admin/activity/now", headers=H(admin))
check(r.status_code == 200, "admin now is 200")
now_rows = (r.json() or {}).get("now") or []
check(any(x.get("jti") == "jti-live-1" for x in now_rows), "admin Now lists the inbound shared play")

# dashboard too
r = requests.get(BASE + "/api/settings/dashboard", headers=H(admin))
check(r.status_code == 200, "dashboard is 200")
dash_now = (r.json() or {}).get("now_playing") or []
check(any(x.get("jti") == "jti-live-1" for x in dash_now), "dashboard now_playing lists the inbound shared play")

# Stop by jti ends the peer stream
r = requests.post(BASE + "/api/admin/activity/stop", headers=H(admin), json={"jti": "jti-live-1"})
check(r.status_code == 200 and r.json().get("ok"), "stop by jti is 200")
row = db.row("SELECT ended_at FROM peer_streams WHERE jti='jti-live-1'")
check(row and row["ended_at"], "stop by jti marks the peer stream ended")
check(not any(x.get("jti") == "jti-live-1" for x in fed.now_playing_peers()), "ended stream leaves Now")

# A limited user (no local libraries) can still post progress on a shared title; the guard must not 404
# because of the negative library_id.
useractivity.flush()
before = [e for e in useractivity.query() if e.get("kind") == "play_start" and e.get("title") == "Shared Movie"]
r = requests.post(BASE + "/api/items/%d/progress" % (-ri_id), headers=H(limited),
                  json={"position": 12, "duration": 120})
check(r.status_code in (200, 204, 400, 404, 422) and r.status_code != 401,
      "progress on a shared title is not an auth failure (%s)" % r.status_code)
# the guard runs before the route; even if the route itself has nothing to save, touch should have run
# Give the in-memory registry a moment and flush
time.sleep(0.05)
np = [e for e in useractivity.now_playing() if (e.get("item") or {}).get("id") == -ri_id]
check(np, "progress on a shared title appears in Now on the viewing server")
useractivity.flush()
starts = [e for e in useractivity.query() if e.get("kind") == "play_start" and e.get("item_id") == -ri_id]
check(starts, "progress on a shared title records play_start on the viewing server")
if starts:
    det = starts[0].get("detail") or {}
    check("null" not in str(starts[0].get("title") or ""), "play_start title is not the word null")

# start_remote_play records a play on the viewing server without waiting for progress
# (the other server is mocked; no real network).
def fake_call(*a, **k):
    return 200, {"ticket": "ticket-test", "profile": "1080p",
                 "path": "/api/fed/play/ticket-test/index.m3u8"}, {}


# a second remote item so we don't coalesce with the progress play above
with db.tx() as c:
    c.execute("INSERT INTO remote_items(remote_library_id, remote_item_id, kind, title, year, sort_title, duration, added_at) "
              "VALUES(?,?, 'movie',?,?,?,?,?)", (rl_id, 88, "Other Shared", 2018, "Other Shared", 100, now))
    ri2 = c.execute("SELECT id FROM remote_items WHERE remote_item_id=88").fetchone()[0]

useractivity.flush()
with mock.patch("app.fed.call", fake_call):
    r = requests.post(BASE + "/api/sharing/play", headers=H(admin),
                      json={"item_id": -ri2, "profile": "1080p"})
check(r.status_code == 200 and (r.json() or {}).get("ticket") == "ticket-test",
      "start_remote_play returns the mocked ticket (%s %s)" % (r.status_code, r.text[:160]))
np2 = [e for e in useractivity.now_playing() if (e.get("item") or {}).get("id") == -ri2]
check(np2, "start_remote_play puts the shared title in Now on the viewing server")
check(np2 and np2[0].get("mode") == "shared", "start_remote_play uses mode=shared")
useractivity.flush()
starts2 = [e for e in useractivity.query() if e.get("kind") == "play_start" and e.get("item_id") == -ri2]
check(starts2, "start_remote_play records play_start")
if starts2:
    det = starts2[0].get("detail") or {}
    check(det.get("peer") == "Harbor" or det.get("mode") == "shared",
          "play_start detail names the sharing server or marks mode=shared (%s)" % det)

# coalescing: a later progress heartbeat for the same title does not start a second play
n_before = len(starts2)
r = requests.post(BASE + "/api/items/%d/progress" % (-ri2), headers=H(admin),
                  json={"position": 5, "duration": 100})
time.sleep(0.05)
useractivity.flush()
starts2b = [e for e in useractivity.query() if e.get("kind") == "play_start" and e.get("item_id") == -ri2]
check(len(starts2b) == n_before, "a later progress heartbeat does not record a second play_start")

print()
if fails:
    print("%d FAILED:" % len(fails))
    for m in fails:
        print("  -", m)
    sys.exit(1)
print("all %s checks passed" % "ok")
