"""2.12.7: a restricted user can still see shared libraries they are allowed to see.

The request guard used only user_libraries (positive local ids) when scrubbing JSON
and when listing /api/libraries. Shared libraries have a negative id and are granted
through Sharing, so a viewer with "not all libraries" got "2044 items" over an empty
grid and a Home row with no posters.

    PYTHONPATH=<site with fastapi/uvicorn/requests> python3 tests/test_v2127.py

Made-up logins only. The server runs in this process on 127.0.0.1 (no ffmpeg, no outside network).
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2127-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
import requests  # noqa: E402
import uvicorn  # noqa: E402
from app import auth, db, fed, guard, server  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 12, 7),
      "version is 2.12.7 or later (%s)" % __version__)
check("def allowed_with_remotes" in Path(guard.__file__).read_text(),
      "guard has allowed_with_remotes")
check(bool(guard.RE_LIB.match("/api/libraries/-1/items")),
      "RE_LIB matches a shared library path")
check(bool(guard.RE_LIB.match("/api/libraries/3/items")),
      "RE_LIB still matches a local library path")
check(guard.RE_LIB.match("/api/libraries/-1/items").group(1) == "-1",
      "RE_LIB captures the negative id")

db.migrate()
now = int(time.time())
auth.create_user("admin", "TestPass14!", is_admin=True)
# restricted user: only the local Movies library
auth.create_user("limited", "TestLimit14!", is_admin=False, all_libraries=False, libraries=[])
with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)",
              ("Movies", "movies", TMP, 0, now))
    lib1 = c.execute("SELECT id FROM libraries").fetchone()[0]
    c.execute("INSERT INTO user_libraries(user_id, library_id) VALUES(?,?)",
              (db.row("SELECT id FROM users WHERE username='limited'")["id"], lib1))
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed) "
              "VALUES(?,?, 'video','movie',?,?,?,8,?,0)", (lib1, "/x/Local.mp4", "Local Film", "Local Film", 2000, now))
    c.execute("INSERT INTO peers(server_id, name, url, pubkey, direction, status, created_at) VALUES(?,?,?,?,?,?,?)",
              ("peer-coastal", "Coastal", "http://192.0.2.10:8099", "testkey", "incoming", "active", now))
    peer_id = c.execute("SELECT id FROM peers WHERE server_id='peer-coastal'").fetchone()[0]
    c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count, last_sync) "
              "VALUES(?,?,?,?,?,?)", (peer_id, 1, "Coastal Movies", "movies", 2, now))
    rl_id = c.execute("SELECT id FROM remote_libraries").fetchone()[0]
    c.execute("INSERT INTO remote_items(remote_library_id, remote_item_id, kind, title, year, sort_title, duration, added_at) "
              "VALUES(?,?, 'movie',?,?,?,?,?)", (rl_id, 11, "Shared One", 2019, "Shared One", 120, now))
    c.execute("INSERT INTO remote_items(remote_library_id, remote_item_id, kind, title, year, sort_title, duration, added_at) "
              "VALUES(?,?, 'movie',?,?,?,?,?)", (rl_id, 12, "Shared Two", 2020, "Shared Two", 100, now))
    ri_id = c.execute("SELECT id FROM remote_items WHERE title='Shared One'").fetchone()[0]

limited = db.row("SELECT * FROM users WHERE username='limited'")
# mimic require_user
limited["is_admin"] = 0
limited["libs"] = frozenset(r["library_id"] for r in db.rows(
    "SELECT library_id FROM user_libraries WHERE user_id=?", (limited["id"],)))
expanded = guard.allowed_with_remotes(limited, limited["libs"])
check(lib1 in expanded, "allow-list still includes the granted local library")
check((-rl_id) in expanded, "allow-list also includes the shared library id (%s)" % expanded)
check(guard.allowed_with_remotes(limited, None) is None, "All-libraries users stay unscoped")

# scrub used to drop every shared title because -N was not in user_libraries
payload = {"library": {"id": -rl_id, "is_remote": True}, "items": [
    {"id": -ri_id, "library_id": -rl_id, "title": "Shared One"},
    {"id": 1, "library_id": lib1, "title": "Local Film"},
], "total": 2}
before = guard.scrub(payload, limited["libs"])
check(len(before["items"]) == 1 and before["items"][0]["title"] == "Local Film",
      "without remotes, scrub still drops shared titles (the old bug)")
after = guard.scrub(payload, expanded)
check(len(after["items"]) == 2, "with remotes in the allow-list, scrub keeps shared titles")
check(after["total"] == 2, "total is unchanged")


def _port():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


PORT = _port()
BASE = "http://127.0.0.1:%d" % PORT
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning"),
                 daemon=True).start()
for _ in range(100):
    try:
        requests.get(BASE + "/api/health", timeout=0.3)
        break
    except Exception:
        time.sleep(0.1)
else:
    raise SystemExit("server did not start")


def login(user, pw):
    r = requests.post(BASE + "/api/login", json={"username": user, "password": pw}, timeout=8)
    check(r.status_code == 200, "login %s -> %s" % (user, r.status_code))
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["token"]}


H = login("limited", "TestLimit14!")
r = requests.get(BASE + "/api/libraries", headers=H, timeout=8)
libs = r.json()
ids = [l.get("id") for l in libs]
names = [(l.get("id"), l.get("name"), bool(l.get("is_remote"))) for l in libs]
check(r.status_code == 200 and lib1 in ids, "/api/libraries still lists the local library (%s)" % names)
check(-rl_id in ids, "/api/libraries lists the shared library for a restricted user (%s)" % names)

r = requests.get(BASE + "/api/libraries/%d/items?limit=20" % (-rl_id), headers=H, timeout=8)
d = r.json()
n = len(d.get("items") or [])
check(r.status_code == 200, "shared grid HTTP %s" % r.status_code)
check(n == 2, "shared grid returns the titles (items=%s total=%s)" % (n, d.get("total")))
check(d.get("total") == 2, "shared grid total is 2")
check(all(i.get("is_remote") or int(i.get("id") or 0) < 0 for i in d.get("items") or []),
      "grid items are the shared titles")

r = requests.get(BASE + "/api/home", headers=H, timeout=8)
home = r.json()
remote_rows = [L for L in (home.get("libraries") or [])
               if (L.get("library") or {}).get("is_remote") or (L.get("library") or {}).get("id") == -rl_id]
check(len(remote_rows) == 1, "Home includes the shared library section")
check(remote_rows and len(remote_rows[0].get("items") or []) == 2,
      "Home shared row has the titles (got %s)" % (len(remote_rows[0].get("items") or []) if remote_rows else None))

# a second restricted user who is not in visible_to should not see it
auth.create_user("outsider", "TestOut14!", is_admin=False, all_libraries=False, libraries=[lib1])
# grant only the admin on the remote library
admin_id = db.row("SELECT id FROM users WHERE username='admin'")["id"]
with db.tx() as c:
    c.execute("UPDATE remote_libraries SET visible_to=? WHERE id=?",
              (json.dumps([admin_id]), rl_id))
# admin still sees it; limited should now lose it
H2 = login("limited", "TestLimit14!")
r = requests.get(BASE + "/api/libraries", headers=H2, timeout=8)
ids2 = [l.get("id") for l in r.json()]
check(-rl_id not in ids2, "shared library is hidden once visible_to excludes the user (%s)" % ids2)
r = requests.get(BASE + "/api/libraries/%d/items?limit=20" % (-rl_id), headers=H2, timeout=8)
check(r.status_code in (403, 404), "shared grid is %s when the user may not see that library" % r.status_code)

print()
print("fails=%d" % len(fails))
if fails:
    sys.exit(1)
